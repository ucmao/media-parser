import os
import re
import tempfile
import unittest
from unittest.mock import Mock, patch

from werkzeug.security import generate_password_hash

from app import create_app
from src.api.access import generate_frontend_token, rate_limiter
from src.db import get_db, set_setting, utcnow


class SecurityHardeningTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = create_app({
            "TESTING": True,
            "SECRET_KEY": "test-security-secret",
            "DATABASE": os.path.join(self.temp_dir.name, "security.db"),
        })
        self.client = self.app.test_client()
        with self.app.app_context():
            rate_limiter.reset()

    def tearDown(self):
        self.temp_dir.cleanup()

    @staticmethod
    def _mock_parser():
        parser = Mock()
        parser.get_title_content.return_value = "测试标题"
        parser.get_description.return_value = "测试描述"
        parser.get_real_video_url.return_value = "https://example.com/v.mp4"
        parser.get_video_list.return_value = []
        parser.get_cover_photo_url.return_value = None
        parser.get_author_info.return_value = None
        parser.get_image_list.return_value = []
        parser.get_audio_url.return_value = None
        parser.get_subtitles.return_value = None
        return parser

    def test_demo_parse_blocks_missing_origin_and_token(self):
        self.app.config["ENFORCE_DEMO_SECURITY"] = True

        # 1. 无 Origin / Referer 直接调用被拒
        res1 = self.client.post("/api/parse", json={"text": "https://v.douyin.com/abc/"})
        self.assertEqual(res1.status_code, 403)
        self.assertEqual(res1.get_json()["error_code"], "FORBIDDEN_ORIGIN")

        # 2. 跨站 Origin 被拒
        res2 = self.client.post(
            "/api/parse",
            json={"text": "https://v.douyin.com/abc/"},
            headers={"Origin": "https://evil.example.com"},
        )
        self.assertEqual(res2.status_code, 403)
        self.assertEqual(res2.get_json()["error_code"], "FORBIDDEN_ORIGIN")

        # 3. 伪造同源 Origin 但无前端签名令牌被拒
        res3 = self.client.post(
            "/api/parse",
            json={"text": "https://v.douyin.com/abc/"},
            headers={"Origin": "http://localhost"},
        )
        self.assertEqual(res3.status_code, 403)
        self.assertEqual(res3.get_json()["error_code"], "INVALID_FRONTEND_TOKEN")

        # 4. 非 POST 方法被拒
        res4 = self.client.get("/api/parse?url=https://v.douyin.com/abc/")
        self.assertEqual(res4.status_code, 405)

    @patch("src.api.parse.WebFetcher.fetch_redirect_url", return_value="https://www.douyin.com/video/7341234567890123456")
    @patch("src.api.parse.ParserFactory.create_parser")
    def test_demo_parse_succeeds_with_landing_token_and_blocks_when_homepage_disabled(self, mock_factory, mock_fetch):
        mock_factory.return_value = self._mock_parser()
        self.app.config["ENFORCE_DEMO_SECURITY"] = True

        # 从首页获取合法短期签名令牌
        home_res = self.client.get("/")
        self.assertEqual(home_res.status_code, 200)
        match = re.search(r'<meta name="frontend-api-token" content="([^"]+)">', home_res.get_data(as_text=True))
        self.assertIsNotNone(match)
        token = match.group(1)

        res = self.client.post(
            "/api/parse",
            json={"text": "https://v.douyin.com/abc/"},
            headers={"Origin": "http://localhost", "X-Frontend-Token": token},
        )
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.get_json()["succ"])

        # 关闭首页开关后，/api/parse 也应同步拒绝
        with self.app.app_context():
            set_setting("homepage_enabled", "0")
            get_db().commit()

        res_disabled = self.client.post(
            "/api/parse",
            json={"text": "https://v.douyin.com/abc/"},
            headers={"Origin": "http://localhost", "X-Frontend-Token": token},
        )
        self.assertEqual(res_disabled.status_code, 403)
        self.assertEqual(res_disabled.get_json()["error_code"], "DEMO_DISABLED")

    def test_disabled_user_session_is_invalidated(self):
        with self.app.app_context():
            db = get_db()
            cur = db.execute(
                "INSERT INTO users(username,password_hash,role,active,qps_limit,credits,created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                ("alice", generate_password_hash("password123"), "user", 1, 2, 100, utcnow()),
            )
            user_id = cur.lastrowid
            db.commit()

        with self.client.session_transaction() as sess:
            sess["user_id"] = user_id

        # 启用状态可访问控制台
        res_ok = self.client.get("/console/overview")
        self.assertEqual(res_ok.status_code, 200)

        # 管理员停用账号后，已有会话应立刻失效并重定向到登录页
        with self.app.app_context():
            db = get_db()
            db.execute("UPDATE users SET active=0 WHERE id=?", (user_id,))
            db.commit()

        res_blocked = self.client.get("/console/overview")
        self.assertEqual(res_blocked.status_code, 302)
        self.assertIn("/auth/login", res_blocked.headers.get("Location", ""))

    def test_api_key_like_wildcard_bypass_blocked(self):
        with self.app.app_context():
            db = get_db()
            cur = db.execute(
                "INSERT INTO users(username,password_hash,role,active,qps_limit,credits,created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                ("bob", generate_password_hash("password123"), "user", 1, 5, 100, utcnow()),
            )
            user_id = cur.lastrowid
            db.execute(
                "INSERT INTO api_keys(user_id,name,key,active,created_at) VALUES(?,?,?,?,?)",
                (user_id, "k1", "mp-secretkey1234567890abcd", 1, utcnow()),
            )
            db.commit()

        with self.client.session_transaction() as sess:
            sess["user_id"] = user_id

        # 传入通配符或短前缀不应命中 API Key
        for bad_key in ("%", "mp-%", "mp-________", "mp-s"):
            res = self.client.get(f"/api/v1/parse?url=https://v.douyin.com/abc/&key={bad_key}")
            self.assertEqual(res.status_code, 401, f"bad_key={bad_key} should be rejected")
            self.assertEqual(res.get_json()["error_code"], "INVALID_API_KEY")

    def test_change_password_blocks_open_redirect(self):
        with self.app.app_context():
            db = get_db()
            cur = db.execute(
                "INSERT INTO users(username,password_hash,role,active,qps_limit,credits,created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                ("charlie", generate_password_hash("oldpass123"), "user", 1, 2, 100, utcnow()),
            )
            user_id = cur.lastrowid
            db.commit()

        with self.client.session_transaction() as sess:
            sess["user_id"] = user_id
            sess["csrf_token"] = "valid-csrf"

        res = self.client.post(
            "/auth/change-password",
            data={
                "csrf_token": "valid-csrf",
                "old_password": "oldpass123",
                "new_password": "newpass123",
                "confirm_password": "newpass123",
            },
            headers={"Referer": "https://evil.example.com/phish"},
        )
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res.headers.get("Location"), "/console")

    def test_api_base_url_ignores_forwarded_headers_when_untrusted(self):
        with self.app.test_request_context(
            "/",
            base_url="http://localhost:8051/",
            headers={
                "X-Forwarded-Proto": "https",
                "X-Forwarded-Host": "evil.example.com",
            },
        ):
            from src.auth import api_base_url
            self.assertEqual(api_base_url(), "http://localhost:8051/")

    def test_security_headers_and_cookie_flags(self):
        self.assertTrue(self.app.config["SESSION_COOKIE_HTTPONLY"])
        self.assertEqual(self.app.config["SESSION_COOKIE_SAMESITE"], "Lax")

        self.assertEqual(self.client.get("/").headers.get("Referrer-Policy"), "no-referrer")
        res = self.client.get("/api/health")
        self.assertEqual(res.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(res.headers.get("X-Frame-Options"), "SAMEORIGIN")
        self.assertEqual(res.headers.get("Referrer-Policy"), "strict-origin-when-cross-origin")

    def test_login_rejects_backslash_open_redirect(self):
        with self.app.app_context():
            db = get_db()
            db.execute(
                "INSERT INTO users(username,password_hash,role,active,qps_limit,credits,created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                ("redirect_user", generate_password_hash("password123"), "user", 1, 2, 100, utcnow()),
            )
            db.commit()

        with self.client.session_transaction() as sess:
            sess["csrf_token"] = "login-csrf"

        res = self.client.post(
            "/auth/login?next=/\\evil.example.com",
            data={
                "csrf_token": "login-csrf",
                "username": "redirect_user",
                "password": "password123",
            },
        )
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res.headers.get("Location"), "/console")

    def test_admin_batch_credits_validation_and_commas(self):
        with self.app.app_context():
            db = get_db()
            admin_id = db.execute(
                "INSERT INTO users(username,password_hash,role,active,qps_limit,credits,created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                ("boss", generate_password_hash("admin123"), "admin", 1, 20, -1, utcnow()),
            ).lastrowid
            user_id = db.execute(
                "INSERT INTO users(username,password_hash,role,active,qps_limit,credits,created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                ("member", generate_password_hash("member123"), "user", 1, 2, 10, utcnow()),
            ).lastrowid
            db.commit()

        with self.client.session_transaction() as sess:
            sess["user_id"] = admin_id
            sess["csrf_token"] = "batch-csrf"

        # 1. 勾选模式带千分位逗号应正常解析为 1000
        res1 = self.client.post(
            "/admin/users/batch",
            data={
                "csrf_token": "batch-csrf",
                "action": "adjust_credits",
                "select_mode": "page",
                "ids": str(user_id),
                "credits_mode": "add",
                "credits_amount": "1,000",
            },
        )
        self.assertEqual(res1.status_code, 302)
        with self.app.app_context():
            self.assertEqual(get_db().execute("SELECT credits FROM users WHERE id=?", (user_id,)).fetchone()["credits"], 1010)

        # 2. add 传负数必须被拒绝，不能把用户扣成 -1（无限额度）
        res2 = self.client.post(
            "/admin/users/batch",
            data={
                "csrf_token": "batch-csrf",
                "action": "adjust_credits",
                "select_mode": "page",
                "ids": str(user_id),
                "credits_mode": "add",
                "credits_amount": "-1011",
            },
        )
        self.assertEqual(res2.status_code, 302)
        with self.app.app_context():
            self.assertEqual(get_db().execute("SELECT credits FROM users WHERE id=?", (user_id,)).fetchone()["credits"], 1010)

        # 3. set 传小于 -1 的值必须被拒绝
        res3 = self.client.post(
            "/admin/users/batch",
            data={
                "csrf_token": "batch-csrf",
                "action": "adjust_credits",
                "select_mode": "all",
                "credits_mode": "set",
                "credits_amount": "-5",
            },
        )
        self.assertEqual(res3.status_code, 302)
        with self.app.app_context():
            self.assertEqual(get_db().execute("SELECT credits FROM users WHERE id=?", (user_id,)).fetchone()["credits"], 1010)

    def test_demo_concurrency_slot_uses_sqlite_and_releases(self):
        from src.api.access import demo_concurrency_slot

        with self.app.app_context():
            with demo_concurrency_slot("10.0.0.1", max_per_ip=1, max_global=2) as ok1:
                self.assertTrue(ok1)
                self.assertEqual(get_db().execute("SELECT COUNT(*) FROM demo_inflight").fetchone()[0], 1)
                with demo_concurrency_slot("10.0.0.1", max_per_ip=1, max_global=2) as ok2:
                    self.assertFalse(ok2)
                with demo_concurrency_slot("10.0.0.2", max_per_ip=1, max_global=2) as ok3:
                    self.assertTrue(ok3)
                    with demo_concurrency_slot("10.0.0.3", max_per_ip=1, max_global=2) as ok4:
                        self.assertFalse(ok4)
            self.assertEqual(get_db().execute("SELECT COUNT(*) FROM demo_inflight").fetchone()[0], 0)

    def test_user_is_expired_respects_timezone_offset(self):
        from datetime import datetime, timedelta, timezone
        from src.auth import user_is_expired

        # 未来 1 小时（以 +08:00 偏移表示）不应被误判为已过期
        future_bj = (datetime.now(timezone(timedelta(hours=8))) + timedelta(hours=1)).isoformat(timespec="seconds")
        past_bj = (datetime.now(timezone(timedelta(hours=8))) - timedelta(hours=1)).isoformat(timespec="seconds")
        self.assertFalse(user_is_expired({"role": "user", "expires_at": future_bj}))
        self.assertTrue(user_is_expired({"role": "user", "expires_at": past_bj}))


if __name__ == "__main__":
    unittest.main()
