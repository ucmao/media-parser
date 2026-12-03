from contextlib import contextmanager
import hashlib
import hmac
import random
import re
import secrets
import sys
import threading
import time
from urllib.parse import urlparse

from flask import current_app, has_app_context, request, session

from src.auth import hash_api_key, legacy_hash_api_key, user_is_expired
from src.db import get_db, setting, transaction, utcnow


FRONTEND_TOKEN_TTL_SECONDS = 1800
FRONTEND_TOKEN_MAX_TTL_SECONDS = 7200
DEMO_MAX_CONCURRENT_PER_IP = 2
DEMO_MAX_CONCURRENT_GLOBAL = 6
DEMO_GLOBAL_RATE_LIMIT_PER_MIN = 60

_demo_concurrency_lock = threading.Lock()
_demo_inflight_by_ip = {}
_demo_inflight_global = 0


class SQLiteRateLimiter:
    """使用 SQLite 原子事务在所有 Gunicorn worker 之间共享限流状态。"""

    def consume_many(self, limits):
        normalized = []
        for subject, limit, window_seconds in limits:
            try:
                parsed_limit = int(limit)
                parsed_window = max(1, int(window_seconds))
            except (TypeError, ValueError):
                continue
            if parsed_limit > 0:
                normalized.append((str(subject), parsed_limit, parsed_window))
        if not normalized:
            return None

        now_time = int(time.time())
        exceeded = None
        with transaction(immediate=True) as db:
            # 先校验全部维度是否超限，避免单维度被拦截时仍递增其他共享维度（如 demo_global / 日额度）
            for subject, limit, window_seconds in normalized:
                bucket_start = (now_time // window_seconds) * window_seconds
                bucket_subject = f"{subject}:{window_seconds}"
                row = db.execute(
                    "SELECT count FROM rate_limit_buckets WHERE subject=? AND bucket_second=?",
                    (bucket_subject, bucket_start),
                ).fetchone()
                current_count = row["count"] if row else 0
                if current_count >= limit:
                    exceeded = (subject, limit)
                    break

            if exceeded is None:
                for subject, limit, window_seconds in normalized:
                    bucket_start = (now_time // window_seconds) * window_seconds
                    bucket_subject = f"{subject}:{window_seconds}"
                    db.execute(
                        "INSERT INTO rate_limit_buckets(subject,bucket_second,count) VALUES(?,?,1) "
                        "ON CONFLICT(subject,bucket_second) DO UPDATE SET count=count+1",
                        (bucket_subject, bucket_start),
                    )

            if random.randint(1, 100) == 1:
                db.execute(
                    "DELETE FROM rate_limit_buckets WHERE bucket_second < ?",
                    (now_time - 86400,),
                )
        return exceeded

    def consume(self, subject, limit, window_seconds=1):
        return self.consume_many([(subject, limit, window_seconds)]) is None

    def reset(self):
        if has_app_context():
            db = get_db()
            db.execute("DELETE FROM rate_limit_buckets")
            db.commit()


rate_limiter = SQLiteRateLimiter()


_URL_PATTERN = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)


def sanitize_log_url(value):
    """提取用户提交的原始链接，供运行日志持久化。"""
    if not isinstance(value, str):
        return None
    match = _URL_PATTERN.search(value.strip())
    if not match:
        return None
    return match.group(0).rstrip(".,;:!?)]}，。；：！？）】》")[:4096]


def _request_log_url():
    value = request.args.get("url") or request.args.get("text")
    if value is None and request.form:
        value = request.form.get("url") or request.form.get("text")
    if value is None and request.is_json:
        payload = request.get_json(silent=True) or {}
        if isinstance(payload, dict):
            value = payload.get("url") or payload.get("text")
    return sanitize_log_url(value)


def consume_rate_limit(subject, limit, window_seconds=1):
    return rate_limiter.consume(subject, limit, window_seconds)


def consume_rate_limits(limits):
    return rate_limiter.consume_many(limits)


def get_client_ip():
    # TRUST_PROXY_HEADERS 开启时 app.py 已挂载 ProxyFix(x_for=1)，remote_addr 即为
    # 可信代理（nginx）追加的真实客户端 IP。不要再读取 X-Forwarded-For 的第一项：
    # 那一项由客户端自行填写，可被伪造来绕过限流。
    return request.remote_addr or "127.0.0.1"


def authenticate_api_key():
    if current_app and current_app.config.get("API_ONLY"):
        return None, None
    authorization = request.headers.get("Authorization", "")
    raw_key = authorization[7:].strip() if authorization.lower().startswith("bearer ") else request.args.get("key", "").strip()
    if not raw_key:
        return None, (401, "请提供 API Key", "API_KEY_REQUIRED")
    db = get_db()
    row = db.execute(
        "SELECT k.*, u.username, u.role, u.active user_active, u.expires_at, u.qps_limit user_qps, u.credits user_credits "
        "FROM api_keys k JOIN users u ON u.id=k.user_id WHERE k.key=?",
        (raw_key,),
    ).fetchone()
    if row is None:
        user_id = session.get("user_id")
        if user_id:
            clean_prefix = raw_key.rstrip(".").rstrip("•").strip()
            # 仅允许至少 11 位（如 mp- + 8 位）的掩码前缀匹配，且转义 LIKE 通配符并要求唯一命中
            if len(clean_prefix) >= 11:
                escaped_prefix = (
                    clean_prefix.replace("\\", "\\\\")
                    .replace("%", "\\%")
                    .replace("_", "\\_")
                )
                matches = db.execute(
                    "SELECT k.*, u.username, u.role, u.active user_active, u.expires_at, u.qps_limit user_qps, u.credits user_credits "
                    "FROM api_keys k JOIN users u ON u.id=k.user_id "
                    "WHERE k.user_id=? AND k.key LIKE ? ESCAPE '\\' LIMIT 2",
                    (user_id, f"{escaped_prefix}%"),
                ).fetchall()
                if len(matches) == 1:
                    row = matches[0]
    if row is None:
        return None, (401, "API Key 无效", "INVALID_API_KEY")
    if not row["active"] or not row["user_active"]:
        return None, (403, "API Key 或账号已停用", "API_KEY_DISABLED")
    if user_is_expired(row):
        return None, (403, "账号尚未开通或已到期", "ACCOUNT_EXPIRED")
    if row["role"] != "admin" and row["user_credits"] is not None and row["user_credits"] != -1 and row["user_credits"] <= 0:
        return None, (402, "账号解析积分已耗尽，请联系管理员充值", "INSUFFICIENT_CREDITS")
    limits = [(f"user:{row['user_id']}", row["user_qps"], 1)]
    if row["qps_limit"]:
        limits.append((f"key:{row['id']}", row["qps_limit"], 1))
    exceeded = consume_rate_limits(limits)
    if exceeded:
        subject, limit = exceeded
        level = "账号" if subject.startswith("user:") else "API Key"
        return None, (429, f"请求过于频繁，当前{level}限制为 {limit} QPS", "RATE_LIMITED")
    db.execute("UPDATE api_keys SET last_used_at=? WHERE id=?", (utcnow(), row["id"]))
    db.commit()
    return row, None


def platform_access(platform):
    row = get_db().execute(
        "SELECT enabled,qps_limit FROM platform_settings WHERE platform=?", (platform,)
    ).fetchone()
    if row is not None and not row["enabled"]:
        return 503, f"{platform} 接口维护中", "PLATFORM_DISABLED"
    if row is not None and row["qps_limit"]:
        if not consume_rate_limit(f"platform:{platform}", row["qps_limit"]):
            return 429, f"{platform} 接口请求过于频繁", "PLATFORM_RATE_LIMITED"
    return None


def global_api_enabled():
    return setting("global_api_enabled", "1") == "1"


def demo_enabled():
    return setting("demo_enabled", "1") == "1"


def homepage_enabled():
    return setting("homepage_enabled", "1") == "1"


def _frontend_token_secret():
    secret = current_app.config.get("SECRET_KEY") or ""
    return secret.encode("utf-8")


def generate_frontend_token(ttl_seconds=FRONTEND_TOKEN_TTL_SECONDS):
    """生成用于首页在线体验接口的短期 HMAC 签名令牌。"""
    expires_at = int(time.time()) + max(60, min(int(ttl_seconds), FRONTEND_TOKEN_MAX_TTL_SECONDS))
    nonce = secrets.token_hex(8)
    payload = f"{expires_at}.{nonce}"
    sig = hmac.new(_frontend_token_secret(), f"demo:{payload}".encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def verify_frontend_token(token=None):
    """校验首页下发的短期签名令牌（防无页面直接脚本刷接口）。"""
    raw = (token if token is not None else request.headers.get("X-Frontend-Token", "")).strip()
    if not raw:
        return False
    parts = raw.split(".")
    if len(parts) != 3:
        return False
    exp_str, nonce, sig = parts
    if not exp_str.isdigit() or not nonce or not sig:
        return False
    now = int(time.time())
    expires_at = int(exp_str)
    if expires_at < now or expires_at > now + FRONTEND_TOKEN_MAX_TTL_SECONDS + 60:
        return False
    expected = hmac.new(
        _frontend_token_secret(),
        f"demo:{exp_str}.{nonce}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(sig, expected)


def _normalize_host(netloc):
    return (netloc or "").strip().lower()


def verify_same_origin_request():
    """校验请求来源是否为同源浏览器页面（Origin / Referer / Sec-Fetch-Site）。"""
    sec_fetch_site = (request.headers.get("Sec-Fetch-Site") or "").strip().lower()
    if sec_fetch_site and sec_fetch_site not in {"same-origin", "same-site", "none"}:
        return False

    expected_host = _normalize_host(request.host)
    if not expected_host:
        return False

    origin = (request.headers.get("Origin") or "").strip()
    referer = (request.headers.get("Referer") or "").strip()
    source = origin or referer
    if not source:
        return False

    try:
        parsed = urlparse(source)
    except ValueError:
        return False
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return False
    return _normalize_host(parsed.netloc) == expected_host


@contextmanager
def demo_concurrency_slot(client_ip, max_per_ip=DEMO_MAX_CONCURRENT_PER_IP, max_global=DEMO_MAX_CONCURRENT_GLOBAL):
    """限制在线体验接口的单 IP 并发与全局并发，通过 SQLite 在多 worker 间共享状态。"""
    if has_app_context():
        token = secrets.token_hex(12)
        now = time.time()
        acquired = False
        with transaction(immediate=True) as db:
            db.execute("DELETE FROM demo_inflight WHERE expires_at <= ?", (now,))
            ip_count = db.execute(
                "SELECT COUNT(*) FROM demo_inflight WHERE client_ip = ?", (client_ip,)
            ).fetchone()[0]
            global_count = db.execute("SELECT COUNT(*) FROM demo_inflight").fetchone()[0]
            if ip_count < max_per_ip and global_count < max_global:
                db.execute(
                    "INSERT INTO demo_inflight(token, client_ip, expires_at) VALUES (?, ?, ?)",
                    (token, client_ip, now + 120.0),
                )
                acquired = True
        try:
            yield acquired
        finally:
            if acquired:
                try:
                    with transaction(immediate=True) as db:
                        db.execute("DELETE FROM demo_inflight WHERE token = ?", (token,))
                except Exception:
                    pass
        return

    global _demo_inflight_global
    acquired = False
    with _demo_concurrency_lock:
        ip_count = _demo_inflight_by_ip.get(client_ip, 0)
        if ip_count < max_per_ip and _demo_inflight_global < max_global:
            _demo_inflight_by_ip[client_ip] = ip_count + 1
            _demo_inflight_global += 1
            acquired = True
    try:
        yield acquired
    finally:
        if acquired:
            with _demo_concurrency_lock:
                remaining = _demo_inflight_by_ip.get(client_ip, 1) - 1
                if remaining <= 0:
                    _demo_inflight_by_ip.pop(client_ip, None)
                else:
                    _demo_inflight_by_ip[client_ip] = remaining
                _demo_inflight_global = max(0, _demo_inflight_global - 1)


def record_request(access, platform, path, status_code, error_code, duration_ms):
    if (current_app and (current_app.testing or current_app.config.get("TESTING") or current_app.config.get("API_ONLY"))) or "unittest" in sys.modules or "pytest" in sys.modules:
        return
    db = get_db()
    db.execute(
        "INSERT INTO request_logs(user_id,api_key_id,platform,path,status_code,error_code,duration_ms,input_url,created_at,client_ip) "
        "VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            access["user_id"] if access else None,
            access["id"] if access else None,
            platform,
            path,
            status_code,
            error_code,
            duration_ms,
            _request_log_url(),
            utcnow(),
            get_client_ip(),
        ),
    )
    db.commit()
