"""纯 Python 实现的红果（红果短剧 / 漫剧）匿名 App 协议客户端。
仅依赖 Python 标准库、requests 和 pycryptodome。
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import os
import re
import secrets
import struct
import threading
import time
import urllib.parse
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import requests
from Crypto.Cipher import AES

from configs.logging_config import get_logger

logger = get_logger(__name__)

# Public app identity constants (com.phoenix.read / 红果免费短剧)
PACKAGE = "com.phoenix.read"
VERSION_NAME = "7.3.9.32"
VERSION_CODE = "73932"
PLAYBACK_VERSION_NAME = "7.4.3.32"
PLAYBACK_VERSION_CODE = 74332
AID = "8662"
APP_NAME = "novelread"
DEVICE_PLATFORM = "android"

API_ORIGIN = "https://api5-normal-sinfonlinea.fqnovel.com"
REGISTER_ORIGIN = "https://log5-applog-lq.fqnovel.com"
PATH_REGISTER = "/service/2/device_register/"
PATH_SERIES = "/novel/player/video_detail/v1/"
PATH_PLAYBACK_MODEL = "/novel/player/video_model/v1/"
PATH_PLAYBACK_V5 = "/novel/player/multi_video_model/player/v1"
SITE_ORIGIN = "https://hongguoduanju.com"
PUBLIC_FALLBACK_PLAY_URL = f"{SITE_ORIGIN}/api/video/protected/fallback-play-info"
WEB_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)

# Argus 551 / Ladon 公共协议常量
_PLAYBACK_LICENSE_ID = "1611921764"
_ARGUS_SIGN_KEY = bytes.fromhex("fc78e0a9657a0c748ce51559903ccf03510e51d3cff232d71343e88a321c5304")
_ARGUS_AES_KEY = bytes.fromhex("d31e3718288a1027baab59f146a09a9c")
_ARGUS_AES_IV = bytes.fromhex("ea180a0336ed352fcd24e4d50018ae54")
_ARGUS_MASK = bytes([0xF2, 0xF7, 0xFC, 0xFF, 0xF2, 0xF7, 0xFC, 0xFF])
_ARGUS_TAIL = bytes([0xEA, 0xFB, 0x2C, 0xFE, 0x85, 0x68, 0x51, 0x91, 0x54])

# Default anonymous device profile (Xiaomi 14 / Android 14)
DEFAULT_DEVICE = {
    "brand": "Xiaomi",
    "model": "23127PN0CC",
    "os_version": "14",
    "os_api": 34,
    "build": "UKQ1.230804.001",
    "resolution": "1200*2670",
    "dpi": 460,
    "channel": "xiaomi_8662_64",
    "pad": False,
}

# Portable tt-data / playback URL envelope constants
_TT_ENCRYPT_CONSTANT = bytes.fromhex(
    "4dd4c2e6b83162090e52b3c7a6733ba41cb2462b829ab58a196b39db57177524"
    "f49baf7f08e8d68d26a72e37c1a95a2f1f05a51892aef2949732b62a38aadd58"
)
_TT_ENCRYPT_PREFIX = bytes.fromhex(
    "3176c9b6d71579d7e82179c9e7cbde787b54d541bad3b15f2e8fed92293fa25a"
)

# Playback V5 wire constants (v04.10.03 SDK)
_PLAYBACK_V5_LICENSE = "646637794"
_PLAYBACK_V5_MAGIC = bytes.fromhex("2d4b4fca49750d433fb5ae2c226dcc56")
_PLAYBACK_V5_SIGN_KEY = bytes.fromhex(
    "b23c2a470a20d105dc3f8c4438f8272ed46d6c89ffdcdedd5108698d26e9489d"
)
_PLAYBACK_V5_SBOX = bytes.fromhex(
    "53290fe9e51f316f90f74a7e034d367784ab49237cd0135cdc632c322fd3be0e2624a417ecd9151a7ff64f60730a87f9445ec6ada2f865d22b696c4188f24c0d"
    "f37b75510b939f6bc2fe6883e68bc8c722181ba0bdb08c9871b50c9a16b46eea8eed20ba4b8a14e0fcf1468dbbef05a93e5a9d7dcf06898635c1fd99f5de287a"
    "80c594daaab19b6279fbd75070cb52eb2555c456e39e7839853874e2f0013ac0b64742d8ca10e4b79c955de8b843ce4ed464a6a72ed508091c92e7b3eedd1e1d"
    "d12afac321618fa3d65f9167c982f43d66a53c6a1997585b346dbf9672ff37cdbc073b2dae11453304df00815476b2a13fccdb30b957a8acafe1274002485912"
    "38922563e36406d37a24100b7902a028044e218453c2a399199c9d13dc40c55ba67e502273850ebdc1a2e2188b8f2d9e3cb909b8c46a2a9f4a6dd93007eafa65"
    "b7b3a881aa908cc74f0ad76bbbb58617c37012ca05a469fd44e62eecf1e4272ce860c0ae5eadf99b20d8f0234174006f3f110d7657d01645d4eff8f71471cbfe"
    "1cb2f52648727bf3c9de55153e031b4d61757db63dbf7782eeafe9018a8891362fb14759ac32bab03b349aeb5a377c5156be4c8dfbe13a684bda39cf836697c8"
    "94545fe0f2491acea9fc6252f4ff1e0fe72bd2df6e67a7f635e5bcc6d1a5dd951d89960887a18eb40c785cdb1f80ed42299333ab98cdd67f316cd54346585dcc"
    "d759fb722789b08807cc0fda293f7e5e1819bb0353517020b31d3d00374952bea2c421e862040a9ec892a05b266b7a0d0cc316f483b81af39715657ffe32ad8d"
    "e0c13077646035236ee5363e5f900e9a7cf850a81cd9960b6df73317226f99eaa6fff15cec34acb98246639b918ab2851466a7cdfc4ad1b52c2ae95a58d3734e"
    "47ddd5b7560193f644ef9c408b7dee39b4d6aabf4de761e3252d4c7ba3843187745d55e6a5db05d42b45caed43c0c5d0b64bfa9d94a4a9d8f2f0e1a108dcfd28"
    "8fd2bc1fc7bd675412138169cb09249875ba3b68cfb11180afae104fc9789571c6dfce02413886796ae21e3c488cc21b9f423a066c2eabf98e2fdeeb5776e4f5"
    "d09a515ba58cbbab3e37b09fd4f6d9244df80512e84cd7956be301cf64f1429d58577cc241f3a2c655144f81aaf95a4e108da894b38970561ae9002619fbbac9"
    "1fa922ed202bfc62cb08e0de2a7f3631435f8b47c8a3c563b4db4071ce74c46da6fa696a9e282d1e825d663b93bfd56c48dce1884bb10fccea063929f746443f"
    "d830a4232e53da21a1f2d1bdfebc3a02c10a1b8ad31d04fd616590d272ac737e98eb33af60528716bee78ec0ee8699031177277d9cff32542c67caf5f4459168"
    "1335ae0e178f3409a7803db83892dde5b9b7f0c750e24aef077badd678a09b850b84ec1597e4963cb5e675df1c0d6fb618496ecd76c35c798325590c2fb27a5e"
)

_MEDUSA_V5_VERSION = 5
_MEDUSA_V5_SDK_VERSION = "v04.10.03-ml-android"
_MEDUSA_V5_SDK_CODE = 0x040A0300
_MEDUSA_V5_ENV_VERSION = "v04.10.03.04-bugfix"
_MEDUSA_V5_PACKED_HEAD = 0xCA
_MEDUSA_DEVICE_STATUS = 369
_MEDUSA_DEVICE_FLAGS = bytes([0x04, 0x05, 0, 0, 0, 0, 0, 0])
_MEDUSA_EMULATOR_FLAGS = bytes([0x08, 0, 0, 0, 0, 0, 0, 0])
_MEDUSA_INSTALL_ANCHOR = 1795440816000
_NOT_SET = "!notset!"
_UNSET_INT = -999999
_NO_PERM = "!noperm!"
_NO_PERM_INT = -888888

_F13_V5_IV = (0x79E0F2FB, 0xC8B52570, 0xEBC2F8CD, 0x7C104D93)
_F13_V5_FINAL = (0x19BE4866, 0xE85986B4, 0xE19B326E, 0x71D1D7D4)
_F13_V5_PAD = (0x84, 0x96, 0x77, 0x9D, 0xD4, 0x15, 0x0B, 0xF8)
_F13_V5_K = (
    0xA7AEFE20, 0x7149F1D6, 0x47E4CA07, 0xE9B58F67, 0x93B924DE, 0xC614D0F5, 0x38AFE0EF, 0xB2BBAD73,
    0xE24444C3, 0x9D3AEC9B, 0xDF7B37E4, 0xD8B16D40, 0xF8AC31B8, 0x76B9A90B, 0x31D833EE, 0x953FCE64,
    0x6A6B2B48, 0x8C138276, 0x6D24A010, 0x18DA124B, 0xBBEB82EE, 0x39F7EA56, 0x149F4FE1, 0x229946BC,
    0x0327F309, 0xF4F50E66, 0x62D569AA, 0x78419F92, 0x4DB088A7, 0x7430A018, 0xF31D88F4, 0x2F4ED651,
    0x9B13FE59, 0x45C5910D, 0x374BF0EC, 0xD5A5B69E, 0xEFACEB16, 0x714F4811, 0x4C98233B, 0xC9E6E7B1,
    0xD0623B3F, 0xDF5E4F6F, 0xCCB31244, 0xADDAB856, 0x6FAF9C9E, 0x62804E10, 0x6FA7E29D, 0x7E429D51,
    0xCDB31E01, 0xB339E419, 0xE497A8A3, 0xEBECA6BC, 0x1746CD57, 0xFBF4F54A, 0xD5EA2A8B, 0xB4F02ED2,
    0x0512B192, 0xEFAD4D29, 0xD59BEC05, 0x2A1436E2, 0xFAEA73C1, 0x1EBDBAE8, 0x8FF257BD, 0x2D59351D,
)
_F13_V5_ORDER = (
    0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15,
    0, 10, 5, 14, 3, 4, 15, 13, 6, 1, 12, 8, 9, 7, 11, 2,
    8, 10, 3, 1, 14, 3, 7, 2, 5, 0, 13, 9, 11, 4, 15, 12,
    8, 9, 15, 10, 2, 6, 5, 13, 13, 1, 7, 3, 11, 14, 4, 12,
)
_F13_V5_SHIFT = (
    7, 12, 17, 22, 7, 12, 17, 22, 7, 12, 17, 22, 7, 12, 17, 22,
    5, 9, 14, 20, 5, 9, 14, 20, 5, 9, 14, 20, 5, 9, 14, 20,
    4, 11, 16, 23, 4, 11, 16, 23, 4, 11, 16, 23, 4, 11, 16, 23,
    6, 10, 15, 21, 6, 10, 15, 21, 6, 10, 15, 21, 6, 10, 15, 21,
)
_BRANCH0_TT = (
    0xEBB64FAF, 0x07AADCC2, 0xCF3187BF, 0xE01138FF, 0x6D0BFCFF, 0x5A30A3BE, 0xB41AD638, 0x34180EB8,
    0xF233EB6F, 0xB1A584CC, 0xCCC30DC7, 0x47D1DB51, 0xD55653DE, 0x70A84FA1, 0x57473C12, 0xF76F0288,
    0x2C077F0A, 0xDA0DCAD0, 0xFBB86F6C, 0xFDC4CF00, 0x688A020D, 0xE676C6A6, 0x8CD6338B, 0x1A3C8D0E,
    0xCCE8B06B, 0x6AD0ED0B, 0xA0522717, 0xDC71AC83, 0x2285DB71, 0xD5B4DDA6, 0x736F8650, 0x6560306C,
    0x617CE2A6, 0xE423417E, 0x0A40E143, 0x544E4032, 0x88DFFB2A, 0x716C1AE0, 0x4C467A88, 0x05B23BB3,
    0xE1D0B866, 0xBAA3DCB8, 0xAE3374D3, 0xC3381A50, 0x1702F75B, 0xFE6DA368, 0xF0B4CF48, 0x4E0FFBB8,
    0x72AAD10D, 0x26C53A3D, 0xF2BCE0F6, 0xB4557581, 0x4A257FDD, 0x8C3182A2, 0xAB0B3B86, 0x3D5DFB14,
    0x4F103634, 0xD37B52D7, 0x444EFF16, 0xEB0A33D1, 0x6CA86F6E, 0x00284BA7, 0x08387CFA, 0x5FB37586,
)
_BRANCH0_INIT = (
    0x7ABA4FC8, 0x67166507, 0x6403FA00, 0x340F512F,
    984304912, 3005047866, 2874125293, 2152413264,
)

_BOOTSTRAP_HEADER_ORDER = (
    "display_name", "update_version_code", "manifest_version_code", "app_version_minor",
    "aid", "channel", "package", "app_version", "version_code", "os", "os_version", "os_api",
    "device_model", "device_brand", "device_manufacturer", "cpu_abi", "language", "timezone",
    "access", "region", "tz_name", "tz_offset", "cdid", "openudid", "clientudid", "ipv6_list",
    "sim_serial_number", "oaid", "oaid_may_support", "req_id", "device_platform", "guest_mode",
    "is_system_app", "sdk_flavor", "device_id", "install_id",
)

_UNRESERVED = set(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.!~*'()"
)


# ---------------------------------------------------------------------------
# Low-level bitwise, hash, protobuf, and cipher primitives
# ---------------------------------------------------------------------------

def _rol32(value: int, count: int) -> int:
    value &= 0xFFFFFFFF
    n = count & 31
    if n == 0:
        return value
    return ((value << n) | (value >> (32 - n))) & 0xFFFFFFFF


def _ror32(value: int, count: int) -> int:
    value &= 0xFFFFFFFF
    n = count & 31
    if n == 0:
        return value
    return ((value >> n) | (value << (32 - n))) & 0xFFFFFFFF


def _ror64(value: int, count: int) -> int:
    value &= 0xFFFFFFFFFFFFFFFF
    n = count & 63
    if n == 0:
        return value
    return ((value >> n) | (value << (64 - n))) & 0xFFFFFFFFFFFFFFFF


def _ror8(value: int, count: int) -> int:
    value &= 0xFF
    n = count & 7
    if n == 0:
        return value
    return ((value >> n) | (value << (8 - n))) & 0xFF


def _le32(value: int) -> bytes:
    return struct.pack("<I", value & 0xFFFFFFFF)


def _md5_raw(data: bytes) -> bytes:
    return hashlib.md5(data).digest()


def sm3_sum(msg: bytes) -> bytes:
    """GM/T 0004-2012 SM3 hash."""
    h = [
        0x7380166F, 0x4914B2B9, 0x172442D7, 0xDA8A0600,
        0xA96F30BC, 0x163138AA, 0xE38DEE4D, 0xB0FB0E4E,
    ]
    bit_len = len(msg) * 8
    padded = bytearray(msg)
    padded.append(0x80)
    while (len(padded) + 8) % 64 != 0:
        padded.append(0)
    padded.extend(struct.pack(">Q", bit_len))

    for off in range(0, len(padded), 64):
        block = padded[off:off + 64]
        w = list(struct.unpack(">16I", block))
        for j in range(16, 68):
            x = w[j - 16] ^ w[j - 9] ^ _rol32(w[j - 3], 15)
            p1 = x ^ _rol32(x, 15) ^ _rol32(x, 23)
            w.append((p1 ^ _rol32(w[j - 13], 7) ^ w[j - 6]) & 0xFFFFFFFF)
        wp = [w[j] ^ w[j + 4] for j in range(64)]

        a, b, c, d, e, f, g, hh = h
        for j in range(64):
            tj = 0x79CC4519 if j < 16 else 0x7A879D8A
            a_rol12 = _rol32(a, 12)
            ss1 = _rol32((a_rol12 + e + _rol32(tj, j)) & 0xFFFFFFFF, 7)
            ss2 = ss1 ^ a_rol12
            if j < 16:
                ff = a ^ b ^ c
                gg = e ^ f ^ g
            else:
                ff = (a & b) | (a & c) | (b & c)
                gg = (e & f) | ((~e & 0xFFFFFFFF) & g)
            tt1 = (ff + d + ss2 + wp[j]) & 0xFFFFFFFF
            tt2 = (gg + hh + ss1 + w[j]) & 0xFFFFFFFF
            d = c
            c = _rol32(b, 9)
            b = a
            a = tt1
            hh = g
            g = _rol32(f, 19)
            f = e
            e = (tt2 ^ _rol32(tt2, 9) ^ _rol32(tt2, 17)) & 0xFFFFFFFF

        for idx, val in enumerate((a, b, c, d, e, f, g, hh)):
            h[idx] ^= val

    return struct.pack(">8I", *h)


def _varint(value: int) -> bytes:
    value &= 0xFFFFFFFFFFFFFFFF
    out = bytearray()
    while value > 127:
        out.append((value & 127) | 128)
        value >>= 7
    out.append(value)
    return bytes(out)


def _zigzag(value: int) -> int:
    if value >= 0:
        return (value << 1) & 0xFFFFFFFFFFFFFFFF
    return ((value << 1) ^ -1) & 0xFFFFFFFFFFFFFFFF


def _proto_key(tag: int, wire: int) -> bytes:
    return _varint((tag << 3) | wire)


def _proto_bytes(tag: int, body: bytes) -> bytes:
    if not body:
        return b""
    return _proto_key(tag, 2) + _varint(len(body)) + body


def _proto_empty(tag: int) -> bytes:
    return _proto_key(tag, 2) + b"\x00"


def _proto_string(tag: int, text: str) -> bytes:
    return _proto_bytes(tag, text.encode("utf-8"))


def _proto_sint(tag: int, value: int) -> bytes:
    return _proto_key(tag, 0) + _varint(_zigzag(value))


def _proto_float(tag: int, value: float) -> bytes:
    return _proto_key(tag, 5) + struct.pack("<f", value)


def _get_iv(iv: int, data: bytes) -> int:
    value = iv & 0xFFFFFFFF
    for i, b in enumerate(data):
        if i & 1 == 0:
            value = ((value >> 4) ^ value ^ (value << 6) ^ b) & 0xFFFFFFFF
        else:
            inner = ((value >> 7) ^ value ^ (b | (value << 12))) & 0xFFFFFFFF
            value = (~inner) & 0xFFFFFFFF
    return value


def _xor_bytes(a: bytes, b: bytes) -> bytes:
    lb = len(b)
    return bytes(x ^ b[i % lb] for i, x in enumerate(a))


# ---------------------------------------------------------------------------
# tt-data registration envelope & playback URL decryption
# ---------------------------------------------------------------------------

def tt_encrypt(data: bytes) -> bytes:
    """Wrap gzipped ss_app_log payload in the tt-data envelope (74 63 05 10 00 00)."""
    prefix_hash = hashlib.sha512(_TT_ENCRYPT_PREFIX).digest()
    key_iv = hashlib.sha512(prefix_hash + _TT_ENCRYPT_CONSTANT).digest()
    digest = hashlib.sha512(data).digest()
    plain = digest + data
    pad_len = 16 - (len(plain) % 16)
    plain += bytes([pad_len]) * pad_len
    encrypted = AES.new(key_iv[:16], AES.MODE_CBC, key_iv[16:32]).encrypt(plain)
    return b"\x74\x63\x05\x10\x00\x00" + _TT_ENCRYPT_PREFIX + encrypted


def _decode_playback_b64(value: str) -> bytes:
    cleaned = value.strip().replace("+", "-").replace("/", "_").rstrip("=")
    pad = "=" * ((4 - len(cleaned) % 4) % 4)
    return base64.urlsafe_b64decode(cleaned + pad)


def decode_playback_url(value: str, key_seed: str = "") -> Optional[str]:
    """Decode plain, base64, or 0xa8 key_seed AES-CBC encrypted playback URLs."""
    if not value or not isinstance(value, str):
        return None
    s = value.strip()
    if s.startswith(("https://", "http://")):
        return s
    try:
        raw = _decode_playback_b64(s)
    except Exception:
        return None
    if not raw:
        return None
    if raw[0] == 0xA8:
        if len(raw) < 20 or raw[2] != 1 or raw[3] != 0 or (len(raw) - 4) % 16 != 0:
            return None
        try:
            seed_bytes = _decode_playback_b64(key_seed)
        except Exception:
            return None
        if not seed_bytes:
            return None
        first = hashlib.sha512(seed_bytes).digest()
        key_iv = hashlib.sha512(first + _TT_ENCRYPT_CONSTANT).digest()
        plaintext = AES.new(key_iv[:16], AES.MODE_CBC, key_iv[16:32]).decrypt(raw[4:])
        pad_len = plaintext[-1]
        if 0 < pad_len <= 16:
            plaintext = plaintext[:-pad_len]
        raw = plaintext
    try:
        decoded = raw.decode("utf-8", errors="ignore").rstrip("\x00").strip()
    except Exception:
        return None
    return decoded if decoded.startswith(("https://", "http://")) else None


# ---------------------------------------------------------------------------
# Playback V5 signer (x-khronos, x-helios, x-medusa)
# ---------------------------------------------------------------------------

def _encode_component(text: str) -> str:
    out: List[str] = []
    for ch in text.encode("utf-8"):
        c = chr(ch)
        if c in _UNRESERVED:
            out.append(c)
        else:
            out.append(f"%{ch:02X}")
    return "".join(out)


def _encode_query(pairs: Sequence[Tuple[str, str]]) -> str:
    return "&".join(f"{_encode_component(k)}={_encode_component(v)}" for k, v in pairs)


def _query_value(query: str, name: str) -> str:
    for part in query.split("&"):
        if "=" in part:
            k, v = part.split("=", 1)
            if urllib.parse.unquote(k) == name:
                return urllib.parse.unquote(v)
    return ""


def _f13_v5_tail(head: bytes) -> bytes:
    h = 0x20220420
    for i, cb in enumerate(head[:8]):
        if i & 1 == 0:
            h = ((h << 7) ^ cb ^ (h >> 3) ^ h) & 0xFFFFFFFF
        else:
            h = (~(((h << 11) | cb) ^ (h >> 5) ^ h)) & 0xFFFFFFFF
    out = bytearray(_le32(h))
    out[0] &= 0xDB
    out[3] ^= 1
    return bytes(out)


def _f13_v5_head_md5(query_sm3: bytes, body_md5: bytes, ts: int) -> bytes:
    buf = query_sm3 + body_md5 + _le32(ts)
    w = lambda at: struct.unpack_from("<I", buf, at)[0]
    pad = bytes(_ror8(b, (ts - 1) & 7) for b in _F13_V5_PAD)
    m = (
        w(36), w(32), struct.unpack_from("<I", pad, 0)[0], w(24),
        w(40), w(28), struct.unpack_from("<I", pad, 4)[0], w(44),
        w(0), w(4), w(8), 0x1A0,
        w(48), w(16), w(20), w(12),
    )
    iv = [_ror32(v, (ts + 2) & 31) for v in _F13_V5_IV]
    a, b, c, d = iv
    for i in range(64):
        q = i // 16
        if q == 0:
            f = d ^ (b & (c ^ d))
        elif q == 1:
            f = c ^ (d & (b ^ c))
        elif q == 2:
            f = b ^ c ^ d
        else:
            f = c ^ (b | (~d & 0xFFFFFFFF))
        k = _ror32(_F13_V5_K[i], (ts + 3 + q) & 31)
        x = (a + f + m[_F13_V5_ORDER[i]] + k) & 0xFFFFFFFF
        a, b, c, d = d, (b + _rol32(x, _F13_V5_SHIFT[i])) & 0xFFFFFFFF, b, c
    out = bytearray(16)
    for idx, st in enumerate((a, b, c, d)):
        val = ((iv[idx] + st) & 0xFFFFFFFF) ^ _ror32(_F13_V5_FINAL[idx], (ts + 8) & 31)
        struct.pack_into("<I", out, idx * 4, val)
    return bytes(out)


def _expand_words(data: bytes) -> List[int]:
    di = list(struct.unpack(f">{len(data) // 4}I", data))
    di0 = di[0]
    for i in range(112):
        di1 = di[i + 1]
        di14 = di[i + 14]
        r1 = _rol32(di1, 14) ^ _rol32(di1, 25) ^ (di1 >> 3)
        r2 = _rol32(di14, 13) ^ _rol32(di14, 15) ^ (di14 >> 10)
        di.append((di0 + di[i + 9] + r1 + r2) & 0xFFFFFFFF)
        di0 = di1
    return di


def _mix_rounds(state: List[int], rounds: Sequence[int], di: Sequence[int], tt: Sequence[int], iv_v1: int) -> List[int]:
    st = list(state)
    r0, r1, r2, r3, r4, r5, r6, r7, r8, r9, r10 = rounds
    for i in range(r0):
        base = (iv_v1 + i) & 0xFFFFFFFF
        w = di[base & 127]
        n1 = ((st[r3] ^ st[r4]) & st[r1]) ^ st[r3]
        n2 = _rol32(st[r1], 26) ^ _rol32(st[r1], 21) ^ _rol32(st[r1], 7)
        n4 = (w + n1 + n2 + tt[base & 63] + st[r5]) & 0xFFFFFFFF
        n5 = _rol32(st[r2], 30) ^ _rol32(st[r2], 19) ^ _rol32(st[r2], 10)
        n6 = (st[r2] & st[r6]) | ((st[r2] | st[r6]) & st[r7])
        n7 = (n5 + n6) & 0xFFFFFFFF
        old = st[r9]
        st = [st[-1]] + st[:-1]
        st[r10] = (n7 + n4) & 0xFFFFFFFF
        st[r8] = (old + n4) & 0xFFFFFFFF
    return st


def _f13_v5_head_sha(query_sm3: bytes, body_md5: bytes, ts: int) -> bytes:
    seed = 0x9D4A97C2
    count = (seed + ts) & 0xFFFFFFFF
    table = [_ror32(v, count + 1) for v in _BRANCH0_TT]
    shift = (count + 2) & 7
    pad = bytes(((v | (v << 8)) >> shift) & 0xFF for v in (0xFA, 0x45, 0x61, 0xD7))
    words = _expand_words(query_sm3 + body_md5 + _le32(ts) + pad + b"\x00\x00\x00\x00\x00\x00\x01\xa0")
    initial = [_ror32(v, count) for v in _BRANCH0_INIT]
    state = _mix_rounds(initial, (96, 1, 3, 4, 0, 6, 5, 2, 0, 7, 7), words, table, seed)
    result = bytearray(32)
    for i, v in enumerate(state):
        struct.pack_into(">I", result, i * 4, (v + initial[i]) & 0xFFFFFFFF)
    return bytes(result[i] ^ result[i + 16] for i in range(16))


def _f13_v5(query_sm3: bytes, body_md5: bytes, ts: int) -> Optional[bytes]:
    variant = _get_iv(_get_iv(_get_iv(0x20230928, query_sm3), body_md5), _le32(ts)) & 15
    if variant == 5:
        head = _f13_v5_head_md5(query_sm3, body_md5, ts)
    elif variant == 12:
        head = _f13_v5_head_sha(query_sm3, body_md5, ts)
    else:
        return None
    return head + _f13_v5_tail(head)


def _helios_v5(ts: int, rand_u32: int) -> str:
    seed = _md5_raw(_le32(rand_u32) + AID.encode("ascii"))
    ascii_hex = seed.hex().encode("ascii")
    words = list(struct.unpack("<4Q", ascii_hex))
    table = [words[0]]
    b0 = words[0]
    b8 = words[1]
    queue = words[2:]
    for i in range(34):
        x8 = (_ror64(b8, 8) + b0) & 0xFFFFFFFFFFFFFFFF
        x8 ^= i
        queue.append(x8)
        x8 ^= _ror64(b0, 61)
        table.append(x8)
        b0 = x8
        b8 = queue.pop(0)
    text = f"{ts}-{_PLAYBACK_V5_LICENSE}-{AID}".encode("ascii")
    pad_len = 16 - (len(text) % 16)
    text += bytes([pad_len]) * pad_len
    out = bytearray(_le32(rand_u32))
    for at in range(0, len(text), 16):
        a, b = struct.unpack_from("<2Q", text, at)
        for key in table[:34]:
            b = key ^ ((a + _ror64(b, 8)) & 0xFFFFFFFFFFFFFFFF)
            a = b ^ _ror64(a, 61)
        out.extend(struct.pack("<2Q", a, b))
    return base64.b64encode(bytes(out)).decode("ascii")


def _xmxor(data: bytes, key: bytes) -> bytes:
    n = len(data)
    enc = bytearray(n)
    for i in range(n):
        at = (i * 4) & 28
        d0 = key[at]
        d1 = key[at + 1]
        d2 = ((((data[i] << 4) | (data[i] >> 4)) & 0xFF) + d0) & 0xFF
        d2 = ((~d2) ^ d1) & 0xFF
        d2 = ((d2 << 3) | (d2 >> 5)) & 0xFF
        d2 = (d2 + d1) & 0xFF
        d2 ^= d0
        enc[n - i - 1] = (~d2) & 0xFF
    last = enc[n - 1] ^ enc[n - 2]
    first = enc[0]
    enc[0] = (((~last) & 0xFF) + first) & 0xFF
    enc[1] = ((enc[0] ^ enc[n - 1] ^ 254) + enc[1]) & 0xFF
    shifted = ((enc[1] << 3) | (enc[1] >> 5)) & 0xFF
    fix2 = (((last - first) & 0xFF) ^ (shifted ^ 2)) & 0xFF
    enc[2] = (enc[2] + fix2) & 0xFF
    for i in range(n - 4):
        sh = ((enc[i + 2] << 3) | (enc[i + 2] >> 5)) & 0xFF
        temp = sh ^ enc[i + 1] ^ ((i + 3) & 0xFF)
        enc[i + 3] = (((~temp) & 0xFF) + enc[i + 3]) & 0xFF
    enc[n - 1] ^= enc[n - 2]
    total = sum(enc[1:]) & 0xFF
    enc[0] = ((enc[0] ^ enc[1]) + total) & 0xFF
    return bytes(enc)


def _key_hash(sign_key: bytes, rand_u32: int) -> Tuple[bytes, bytes]:
    digest = sm3_sum(sign_key + _le32(rand_u32) + sign_key)
    d1 = (rand_u32 >> 16) & 0xFF
    d2 = ((d1 << 11) | (rand_u32 >> 24)) & 0xFFFFFFFF
    d2 ^= d1 >> 5
    d2 ^= d1
    d2 = (~d2) & 0xFFFFFFFF
    return digest, _le32(d2)


def _expand_aes_with(key: bytes, init: int, box: bytes) -> List[List[int]]:
    initial = _le32(init) * 4
    expanded = bytearray(_xor_bytes(initial, key)) + bytearray(32)
    rounds = 8
    for i in range(4, 12):
        at = 4 * (i - 1)
        a, b, c, d = expanded[at], expanded[at + 1], expanded[at + 2], expanded[at + 3]
        if i & 3 == 0:
            t = ((init >> (rounds & 24)) ^ box[b]) & 255
            b, c, d, a = box[c], box[d], box[a], t
        rounds += 2
        expanded[at + 4] = a ^ expanded[at - 12]
        expanded[at + 5] = b ^ expanded[at - 11]
        expanded[at + 6] = c ^ expanded[at - 10]
        expanded[at + 7] = d ^ expanded[at - 9]
    return [list(expanded[i * 4:i * 4 + 4]) for i in range(12)]


def _aes_v3_block(value: bytes, box: bytes, con2: Sequence[int], order: Sequence[int], keys: List[List[int]]) -> bytes:
    state = [list(value[i * 4:i * 4 + 4]) for i in range(4)]

    def add_con(key_slice: List[List[int]]) -> None:
        for i in range(4):
            for j in range(4):
                state[i][j] ^= key_slice[i][con2[j]]

    add_con(keys[0:4])
    for r in range(1, 3):
        # sub
        for i in range(4):
            for j in range(4):
                state[i][j] = box[state[i][j]]
        old = [row[:] for row in state]
        for i in range(4):
            state[i] = old[con2[i]]
        # shift
        flat = [state[i][j] for i in range(4) for j in range(4)]
        for i in range(16):
            state[i // 4][i % 4] = flat[order[i]]
        if r == 1:
            old2 = [row[:] for row in state]
            for i in range(4):
                for j in range(4):
                    state[i][j] = old2[i][con2[j]]
            # mixColumns
            for i in range(4):
                t = state[0][i] ^ state[1][i] ^ state[2][i] ^ state[3][i]
                u = state[0][i]
                for row_idx, nxt_val in ((0, state[1][i]), (1, state[2][i]), (2, state[3][i]), (3, u)):
                    x = state[row_idx][i] ^ nxt_val
                    xt = ((x << 1) ^ (0x1B if (x & 128) else 0)) & 0xFF
                    state[row_idx][i] ^= t ^ xt
        add_con(keys[r * 4:r * 4 + 4])

    for i in range(4):
        for j in range(4):
            state[i][j] ^= keys[4 + i][j]
    return bytes(state[i][j] for i in range(4) for j in range(4))


def _encrypt_playback_v5(data: bytes, key: bytes, iv: bytes, ts: int) -> bytes:
    word = ts & 3
    box = _PLAYBACK_V5_SBOX[word * 256:(word + 1) * 256]
    initial = (0xBBB5DE72, 0xD4638D5B, 0x92A5F73B, 0x89F8A1C9)[word]
    con2 = ((2, 0, 3, 1), (1, 3, 2, 0), (3, 2, 1, 0), (2, 3, 1, 0))[word]
    order = (
        (0, 9, 14, 15, 4, 13, 2, 7, 8, 1, 6, 3, 12, 5, 10, 11),
        (0, 9, 14, 11, 4, 13, 2, 3, 8, 1, 6, 15, 12, 5, 10, 7),
        (0, 9, 14, 3, 4, 13, 2, 15, 8, 1, 6, 11, 12, 5, 10, 7),
        (0, 9, 14, 15, 4, 13, 2, 3, 8, 1, 6, 11, 12, 5, 10, 7),
    )[word]
    keys = _expand_aes_with(key, initial, box)
    wire = (6, 5, 3, 4, 2, 7, 1, 0)
    compact = (1, 7, 3, 6, 2, 0, 4, 5)

    plain = bytearray(32)
    n = len(data)
    for i in range(31):
        val = 0
        for j in range(8):
            at = i * 8 + j
            if at < n:
                val |= ((data[at] >> wire[j]) & 1) << compact[j]
        plain[i] = val
    plain[31] = 1

    first = _aes_v3_block(_xor_bytes(bytes(plain[:16]), iv), box, con2, order, keys)
    second = _aes_v3_block(_xor_bytes(bytes(plain[16:]), first), box, con2, order, keys)
    bits = first + second

    out = bytearray(data)
    for i in range(31):
        bval = bits[i]
        for j in range(8):
            at = i * 8 + j
            if at < n:
                w = wire[j]
                out[at] = (out[at] & (~(1 << w) & 0xFF)) | (((bval >> compact[j]) & 1) << w)
    return bytes([bits[31]]) + bytes(out)


# ---------------------------------------------------------------------------
# Medusa V5 process/device environment & assembly
# ---------------------------------------------------------------------------

@dataclass
class _MedusaDevice:
    app_version: str
    model: str
    brand: str
    os_version: str
    install_millis: int
    storage_gb: float
    storage_free_gb: float
    memory_gb: float
    memory_free_gb: float


@dataclass
class _MedusaEnv:
    pid: int
    ppid: int
    launch_millis: int
    clock18: int = 766353820
    clock19: int = 16
    clock20: int = -1072050540
    channel: str = "xiaomi_8662_64"
    un_h: int = 2398682137
    sts: int = 27
    fkd: int = 1963693275
    pd: int = 1442983616
    lp: str = "2|520830913092|521433182354|2078052786776|1081701896"
    fl: str = "0|0|2523408538|2586339478|997724116|0|0|0|0|606600138"
    status: int = _MEDUSA_DEVICE_STATUS
    device: Optional[_MedusaDevice] = None

    def flags(self) -> bytes:
        return _MEDUSA_DEVICE_FLAGS if self.device is not None else _MEDUSA_EMULATOR_FLAGS


_PROCESS_LOCK = threading.Lock()
_PROCESS_ENV: Optional[_MedusaEnv] = None
_MEDUSA_COUNTER: int = 0


def _get_process_env() -> _MedusaEnv:
    global _PROCESS_ENV
    with _PROCESS_LOCK:
        if _PROCESS_ENV is None:
            now_ns = time.time_ns()
            _PROCESS_ENV = _MedusaEnv(
                pid=3000 + (now_ns % 25000),
                ppid=500 + ((now_ns // 25000) % 700),
                launch_millis=now_ns // 1_000_000,
            )
        return _PROCESS_ENV


def _next_medusa_count() -> int:
    global _MEDUSA_COUNTER
    with _PROCESS_LOCK:
        if _MEDUSA_COUNTER == 0:
            _MEDUSA_COUNTER = 20 + (time.time_ns() % 100)
        _MEDUSA_COUNTER += 1
        return _MEDUSA_COUNTER


def _medusa_device_of(query: str, device_id: str) -> Optional[_MedusaDevice]:
    model = _query_value(query, "device_type")
    if not model:
        return None
    h = hashlib.sha256(f"medusa-device\x00{device_id}".encode("utf-8")).digest()
    pick = lambda idx, mod: struct.unpack_from("<I", h, idx * 4)[0] % mod
    storage = (106.83, 108.57, 229.36, 233.91, 487.62)[pick(0, 5)] + pick(1, 400) / 1000.0
    memory = (5.37, 7.42, 11.18, 15.07)[pick(2, 4)] + pick(3, 90) / 1000.0
    day = 24 * 60 * 60 * 1000
    return _MedusaDevice(
        app_version=_query_value(query, "version_name"),
        model=model,
        brand=_query_value(query, "device_brand"),
        os_version=_query_value(query, "os_version"),
        install_millis=_MEDUSA_INSTALL_ANCHOR - day - pick(4, 20 * day),
        storage_gb=storage,
        storage_free_gb=storage * (0.25 + pick(5, 500) / 1000.0),
        memory_gb=memory,
        memory_free_gb=0.35 + pick(6, 900) / 1000.0,
    )


def _assemble_medusa_v5(
    query_sm3: bytes,
    digest: bytes,
    ts: int,
    device_id: str,
    env: _MedusaEnv,
    rnd_msg: int,
    rnd_key: int,
    rnd_packed: int,
) -> str:
    unset = 694367
    if env.device is not None:
        d = env.device
        counters = b"".join([
            _proto_sint(1, _next_medusa_count()),
            _proto_sint(2, 5),
            _proto_sint(3, unset),
            _proto_sint(5, unset),
        ])
        app_ver = _proto_string(7, d.app_version)
        uptime = max(1, ts - env.launch_millis // 1000)
        version = d.app_version or _NOT_SET
        now_ms = ts * 1000 + (rnd_msg % 1000)
        dev_block = b"".join([
            _proto_sint(1, 1),
            _proto_string(3, AID),
            _proto_string(4, device_id),
            _proto_string(5, _NOT_SET),
            _proto_string(6, _NO_PERM),
            _proto_sint(7, _NO_PERM_INT),
            _proto_sint(8, _NO_PERM_INT),
            _proto_sint(9, 2),
            _proto_sint(10, _NO_PERM_INT),
            _proto_string(11, _NOT_SET),
            _proto_string(12, "Asia/Shanghai,8"),
            _proto_string(13, "zh_CN"),
            _proto_sint(14, 8),
            _proto_float(16, d.storage_gb),
            _proto_float(17, d.storage_free_gb),
            _proto_float(18, d.memory_gb),
            _proto_float(19, d.memory_free_gb),
            _proto_float(20, d.storage_gb * 2.0),
            _proto_float(21, d.storage_free_gb * 2.0),
            _proto_string(22, d.os_version or _NOT_SET),
            _proto_sint(23, 60),
            _proto_sint(24, 10),
            _proto_sint(25, d.install_millis),
            _proto_sint(26, env.launch_millis + 540),
            _proto_sint(27, d.install_millis),
            _proto_sint(28, now_ms),
            _proto_sint(29, 1),
            _proto_string(30, d.model or _NOT_SET),
            _proto_string(31, d.brand or _NOT_SET),
            _proto_string(32, _NOT_SET),
            _proto_string(33, _NOT_SET),
            _proto_string(34, _NOT_SET),
            _proto_string(35, d.brand or _NOT_SET),
            _proto_string(36, _NOT_SET),
            _proto_sint(38, 3),
            _proto_sint(40, env.launch_millis),
        ])
        env_block = b"".join([
            _proto_sint(1, uptime),
            _proto_string(6, _MEDUSA_V5_ENV_VERSION),
            _proto_sint(7, env.pid),
            _proto_string(8, env.channel),
            _proto_bytes(12, dev_block),
            _proto_empty(13),
            _proto_string(14, version),
            _proto_sint(15, env.ppid),
            _proto_sint(18, ts + env.clock18),
            _proto_sint(19, ts + env.clock19),
            _proto_sint(20, ts + env.clock20),
        ])
    else:
        counters = b"".join([
            _proto_sint(1, unset),
            _proto_sint(2, unset),
            _proto_sint(3, unset),
            _proto_sint(5, unset),
        ])
        app_ver = b""
        dev_parts = [_proto_sint(1, 1), _proto_string(3, AID), _proto_string(4, device_id)]
        for tag in range(5, 41):
            if tag in (5, 6, 11, 12, 13, 15, 22) or 30 <= tag <= 37:
                dev_parts.append(_proto_string(tag, _NOT_SET))
            elif tag in (7, 8, 9, 10, 14, 23, 24, 25, 27, 29, 38):
                dev_parts.append(_proto_sint(tag, _UNSET_INT))
            elif 16 <= tag <= 21:
                dev_parts.append(_proto_float(tag, float(_UNSET_INT)))
            elif tag in (26, 28, 40):
                dev_parts.append(_proto_sint(tag, env.launch_millis))
        env_block = b"".join([
            _proto_string(6, _MEDUSA_V5_ENV_VERSION),
            _proto_sint(7, env.pid),
            _proto_string(8, env.channel),
            _proto_bytes(12, b"".join(dev_parts)),
            _proto_empty(13),
            _proto_string(14, _NOT_SET),
            _proto_sint(15, env.ppid),
            _proto_sint(18, ts + env.clock18),
            _proto_sint(19, ts + env.clock19),
            _proto_sint(20, ts + env.clock20),
        ])

    env_json = (
        f'{{"cmr":16777216,"cmr2":16777216,"un_h":{env.un_h},"vpn":0,"sts":{env.sts},'
        f'"kd":0,"fkd":{env.fkd},"pd":{env.pd},"lp":{json.dumps(env.lp)},'
        f'"fl":{json.dumps(env.fl)},"dyn":"","do":0,"tk":true}}'
    )
    flags = env.flags()
    message = b"".join([
        _proto_bytes(1, _PLAYBACK_V5_MAGIC),
        _proto_sint(2, _MEDUSA_V5_VERSION),
        _proto_sint(3, rnd_msg),
        _proto_string(4, AID),
        _proto_string(5, device_id),
        _proto_string(6, _PLAYBACK_V5_LICENSE),
        app_ver,
        _proto_string(8, _MEDUSA_V5_SDK_VERSION),
        _proto_sint(9, _MEDUSA_V5_SDK_CODE),
        _proto_bytes(10, flags),
        _proto_sint(12, ts),
        _proto_bytes(13, digest),
        _proto_bytes(14, query_sm3[:6]),
        _proto_bytes(15, counters),
        _proto_sint(17, ts),
        _proto_string(20, "none"),
        _proto_sint(21, env.status),
        _proto_bytes(23, env_block),
        _proto_string(24, env_json),
    ])

    khash, seed = _key_hash(_PLAYBACK_V5_SIGN_KEY, rnd_key)
    transformed = bytearray(flags + _xmxor(message, khash))
    transformed.reverse()
    for i in range(len(transformed)):
        transformed[i] ^= seed[(~i) & 3]
    check = (0x18000001 | ((query_sm3[0] & 63) << 14) | ((digest[0] & 63) << 8)) & 0xFFFFFFFF
    packed = (
        bytes([_MEDUSA_V5_PACKED_HEAD])
        + _le32(rnd_packed)
        + _le32(check)
        + bytes(transformed)
        + bytes([(rnd_key >> 16) & 0xFF, (rnd_key >> 24) & 0xFF])
    )
    aes_key = _md5_raw(_PLAYBACK_V5_SIGN_KEY[:16])
    aes_iv = _md5_raw(_PLAYBACK_V5_SIGN_KEY[16:])
    encrypted = _encrypt_playback_v5(packed, aes_key, aes_iv, ts)

    prefix = bytearray(_le32(_MEDUSA_V5_VERSION) + _PLAYBACK_V5_MAGIC)
    for i in range(len(prefix)):
        prefix[i] ^= (ts >> ((i & 3) * 8)) & 0xFF
    wire = bytes(prefix) + bytes([rnd_key & 0xFF, (rnd_key >> 8) & 0xFF, 0, 1]) + encrypted
    return base64.b64encode(wire).decode("ascii")


def sign_playback_v5(
    pairs: Sequence[Tuple[str, str]],
    now_millis: int,
    body: Optional[bytes],
) -> Tuple[str, Dict[str, str]]:
    """Sign a V5 playback request (returns signed query string and signature headers)."""
    ts = (now_millis // 1000) & 0xFFFFFFFF
    body_md5 = _md5_raw(body) if body is not None else (b"\x00" * 16)
    with_ticket = list(pairs)
    slot = next((i for i, (k, _) in enumerate(with_ticket) if k == "_rticket"), -1)
    if slot < 0:
        with_ticket.append(("_rticket", ""))
        slot = len(with_ticket) - 1

    for offset in range(1024):
        with_ticket[slot] = ("_rticket", str(now_millis + offset))
        query = _encode_query(with_ticket)
        query_sm3 = sm3_sum(query.encode("utf-8"))
        digest = _f13_v5(query_sm3, body_md5, ts)
        if digest is None:
            continue
        rnd_bytes = secrets.token_bytes(16)
        rnd_msg, rnd_key, rnd_packed, rnd_helios = struct.unpack("<4I", rnd_bytes)
        device_id = _query_value(query, "device_id")
        base_env = _get_process_env()
        env = _MedusaEnv(
            pid=base_env.pid,
            ppid=base_env.ppid,
            launch_millis=base_env.launch_millis,
            device=_medusa_device_of(query, device_id),
        )
        headers: Dict[str, str] = {
            "x-khronos": str(ts),
            "x-helios": _helios_v5(ts, rnd_helios),
            "x-medusa": _assemble_medusa_v5(
                query_sm3,
                digest,
                ts,
                device_id,
                env,
                rnd_msg & 0x7FFFFFFF,
                rnd_key & 0x7FFFFFFF,
                rnd_packed & 0x7FFFFFFF,
            ),
        }
        if body is not None:
            headers["Content-Type"] = "application/json; charset=utf-8"
            headers["x-ss-stub"] = body_md5.hex().upper()
        return query, headers

    raise RuntimeError("playback V5 signing branch unavailable")


def _rol64(value: int, count: int) -> int:
    value &= 0xFFFFFFFFFFFFFFFF
    n = count & 63
    if n == 0:
        return value
    return ((value << n) | (value >> (64 - n))) & 0xFFFFFFFFFFFFFFFF


def _reverse_bits(value: int) -> int:
    res = 0
    for i in range(8):
        res = (res << 1) | ((value >> i) & 1)
    return res


def _x_gorgon_flags(query: str, body: Optional[bytes], khronos: int, rand_u16: int, flags: bytes) -> str:
    q_md5 = _md5_raw(query.encode("utf-8"))
    b_md5 = _md5_raw(body) if body is not None else (b"\x00" * 16)
    inp = q_md5[:4] + b_md5[:4] + b"\x00\x00\x00\x00" + _le32(_MEDUSA_V5_SDK_CODE) + struct.pack(">I", khronos & 0xFFFFFFFF)
    key = bytes([0x4A, flags[0], 0x16, (rand_u16 >> 8) & 0xFF, 0x47, 0x6C, flags[1], rand_u16 & 0xFF])
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) & 255
        s[i] = s[j]
    out = bytearray(len(inp))
    i = j = 0
    for idx, val in enumerate(inp):
        i = (i + 1) & 255
        x = s[i]
        j = (j + x) & 255
        y = s[j]
        s[i] = y
        out[idx] = val ^ s[(y + y) & 255]
    n = len(out)
    for idx in range(n):
        v = out[idx]
        swapped = ((v >> 4) | (v << 4)) & 0xFF
        nxt = out[idx + 1] if idx + 1 < n else out[0]
        out[idx] = (~(_reverse_bits(nxt ^ swapped) ^ 20)) & 0xFF
    prefix = bytes([0x84, 0x04, rand_u16 & 0xFF, (rand_u16 >> 8) & 0xFF, flags[0], flags[1]])
    return (prefix + bytes(out)).hex()


def _pkcs7_pad(data: bytes) -> bytes:
    pad = 16 - (len(data) % 16)
    return data + bytes([pad]) * pad


def _pb_varint(tag: int, value: int) -> bytes:
    return _proto_key(tag, 0) + _varint(value)


def _pb_bytes(tag: int, body: bytes) -> bytes:
    return _proto_key(tag, 2) + _varint(len(body)) + body


def _pb_string(tag: int, text: str) -> bytes:
    return _pb_bytes(tag, text.encode("utf-8"))


def _simon_key_schedule() -> List[int]:
    k = list(struct.unpack("<4Q", _ARGUS_SIGN_KEY))
    z = 0x3DC94C3A046D678B
    for i in range(4, 72):
        x = _ror64(k[i - 1], 3) ^ k[i - 3]
        x ^= _ror64(x, 1)
        bit = (z >> ((i - 4) % 62)) & 1
        k.append(((~k[i - 4] & 0xFFFFFFFFFFFFFFFF) ^ x ^ bit ^ 3) & 0xFFFFFFFFFFFFFFFF)
    return k


_SIMON_KEYS = _simon_key_schedule()


def _argus_header(query: str, body_md5: bytes, ts: int, nonce: int, aid: str, device_id: str, install_id: str) -> str:
    body_hash = sm3_sum(body_md5)
    query_hash = sm3_sum(query.encode("utf-8") if query else (b"\x00" * 16))
    counters = _pb_varint(1, 1) + _pb_varint(2, 1) + _pb_varint(3, 1) + _pb_varint(7, 0xC792ECCC)
    device = _pb_string(1, "NX551J") + _pb_varint(2, 8196) + _pb_varint(4, 0x80E0D800)
    bean = b"".join([
        _pb_varint(1, 1077940818),
        _pb_varint(2, 2),
        _pb_varint(3, nonce & 0xFFFFFFFF),
        _pb_string(4, aid),
        _pb_string(5, device_id),
        _pb_string(6, _PLAYBACK_LICENSE_ID),
        _pb_string(7, _query_value(query, "version_name")),
        _pb_string(8, "v04.04.05-ov-android"),
        _pb_varint(9, 134744640),
        _pb_bytes(10, b"\x00" * 8),
        _pb_varint(11, 0),
        _pb_varint(12, (ts & 0xFFFFFFFF) << 1),
        _pb_bytes(13, body_hash[:6]),
        _pb_bytes(14, query_hash[:6]),
        _pb_bytes(15, counters),
        _pb_string(16, install_id),
        _pb_string(20, "none"),
        _pb_varint(21, 738),
        _pb_bytes(23, device),
        _pb_varint(25, 2),
    ])
    plain = bytearray(_pkcs7_pad(bean))
    for at in range(0, len(plain), 16):
        a, b = struct.unpack_from("<2Q", plain, at)
        for rk in _SIMON_KEYS:
            a, b = b, (a ^ (_rol64(b, 1) & _rol64(b, 8)) ^ _rol64(b, 2) ^ rk) & 0xFFFFFFFFFFFFFFFF
        struct.pack_into("<2Q", plain, at, a, b)

    frame = bytearray(_ARGUS_MASK + bytes(plain) + _ARGUS_TAIL)
    for i in range(len(_ARGUS_MASK), len(frame)):
        frame[i] ^= _ARGUS_MASK[i % len(_ARGUS_MASK)]
    frame.reverse()
    padded = _pkcs7_pad(bytes(frame) + b"ao")
    encrypted = AES.new(_ARGUS_AES_KEY, AES.MODE_CBC, _ARGUS_AES_IV).encrypt(padded)
    return base64.b64encode(b"\xf2\x81" + encrypted).decode("ascii")


def _ladon_header(ts: int, nonce: int, aid: str) -> str:
    seed = _le32(nonce)
    hex_key = _md5_raw(seed + aid.encode("ascii")).hex().encode("ascii")
    k, p0, p1, p2 = struct.unpack("<4Q", hex_key)
    keys: List[int] = []
    for i in range(34):
        keys.append(k)
        x = ((_ror64(p0, 8) + k) & 0xFFFFFFFFFFFFFFFF) ^ i
        p0, p1, p2 = p1, p2, x
        k = x ^ _rol64(k, 3)

    plain = bytearray(_pkcs7_pad(f"{ts}-{_PLAYBACK_LICENSE_ID}-{aid}".encode("ascii")))
    for at in range(0, len(plain), 16):
        a, b = struct.unpack_from("<2Q", plain, at)
        for rk in keys:
            b = rk ^ ((a + _ror64(b, 8)) & 0xFFFFFFFFFFFFFFFF)
            a = b ^ _rol64(a, 3)
        struct.pack_into("<2Q", plain, at, a, b)
    return base64.b64encode(seed + bytes(plain)).decode("ascii")


def sign_playback_model_post(
    pairs: Sequence[Tuple[str, str]],
    now_millis: int,
    device_id: str,
    body: bytes,
) -> Tuple[str, Dict[str, str]]:
    """Sign POST /novel/player/video_model/v1/ with Gorgon+Helios+Medusa+Argus+Ladon."""
    body_md5 = _md5_raw(body)
    for offset in range(256):
        ticket = now_millis + offset
        ts = (ticket // 1000) & 0xFFFFFFFF
        with_ticket = list(pairs) + [("ts", str(ts)), ("_rticket", str(ticket))]
        query = _encode_query(with_ticket)
        query_sm3 = sm3_sum(query.encode("utf-8"))
        digest = _f13_v5(query_sm3, body_md5, ts)
        if digest is None:
            continue
        rnd = secrets.token_bytes(24)
        rnd_msg, rnd_key, rnd_packed, rnd_helios, rnd_argus, rnd_ladon = struct.unpack("<6I", rnd)
        rnd_gorgon = rnd_helios & 0xFFFF
        base_env = _get_process_env()
        env = _MedusaEnv(
            pid=base_env.pid,
            ppid=base_env.ppid,
            launch_millis=base_env.launch_millis,
            device=_medusa_device_of(query, device_id),
        )
        aid = _query_value(query, "aid") or AID
        install_id = _query_value(query, "iid")
        headers = {
            "Accept": "application/json; charset=utf-8,application/x-protobuf",
            "Content-Type": "application/json; charset=UTF-8",
            "x-xs-from-web": "0",
            "x-ss-req-ticket": str(ticket),
            "x-tt-request-tag": "t=0;n=0",
            "sdk-version": "2",
            "passport-sdk-version": "50561",
            "x-vc-bdturing-sdk-version": "3.7.2.cn",
            "x-khronos": str(ts),
            "x-gorgon": _x_gorgon_flags(query, body, ts, rnd_gorgon, env.flags()),
            "x-helios": _helios_v5(ts, rnd_helios),
            "x-medusa": _assemble_medusa_v5(
                query_sm3,
                digest,
                ts,
                device_id,
                env,
                rnd_msg & 0x7FFFFFFF,
                rnd_key & 0x7FFFFFFF,
                rnd_packed & 0x7FFFFFFF,
            ),
            "x-argus": _argus_header(query, body_md5, ts, rnd_argus, aid, device_id, install_id),
            "x-ladon": _ladon_header(ts, rnd_ladon, aid),
            "x-tt-dt": "",
            "x-ss-stub": body_md5.hex().upper(),
        }
        return query, headers
    raise RuntimeError("playback model signing branch unavailable")


# ---------------------------------------------------------------------------
# Device profile cache & Hongguo protocol client
# ---------------------------------------------------------------------------

@dataclass
class AnonymousDeviceProfile:
    cdid: str
    openudid: str
    clientudid: str
    oaid: str
    req_id: str
    device_id: str = ""
    install_id: str = ""
    ttreq: str = ""
    store_region: str = ""
    store_region_src: str = ""
    device: Dict[str, Any] = field(default_factory=lambda: dict(DEFAULT_DEVICE))

    def is_ready(self) -> bool:
        return bool(
            self.device_id and self.device_id != "0"
            and self.install_id and self.install_id != "0"
            and self.ttreq
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cdid": self.cdid,
            "openudid": self.openudid,
            "clientudid": self.clientudid,
            "oaid": self.oaid,
            "req_id": self.req_id,
            "device_id": self.device_id,
            "install_id": self.install_id,
            "ttreq": self.ttreq,
            "store_region": self.store_region,
            "store_region_src": self.store_region_src,
            "device": self.device,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AnonymousDeviceProfile":
        dev = dict(DEFAULT_DEVICE)
        if isinstance(data.get("device"), dict):
            dev.update(data["device"])
        return cls(
            cdid=str(data.get("cdid") or uuid.uuid4()),
            openudid=str(data.get("openudid") or secrets.token_hex(8)),
            clientudid=str(data.get("clientudid") or uuid.uuid4()),
            oaid=str(data.get("oaid") or uuid.uuid4()),
            req_id=str(data.get("req_id") or uuid.uuid4()),
            device_id=str(data.get("device_id") or ""),
            install_id=str(data.get("install_id") or ""),
            ttreq=str(data.get("ttreq") or ""),
            store_region=str(data.get("store_region") or ""),
            store_region_src=str(data.get("store_region_src") or ""),
            device=dev,
        )

    @classmethod
    def generate(cls) -> "AnonymousDeviceProfile":
        return cls(
            cdid=str(uuid.uuid4()),
            openudid=secrets.token_hex(8),
            clientudid=str(uuid.uuid4()),
            oaid=str(uuid.uuid4()),
            req_id=str(uuid.uuid4()),
            device=dict(DEFAULT_DEVICE),
        )


def _user_agent(device: Dict[str, Any], version_code: str = VERSION_CODE) -> str:
    return (
        f"{PACKAGE}/{version_code} (Linux; U; Android {device['os_version']}; zh_CN; "
        f"{device['model']}; Build/{device['build']}; "
        f"Cronet/TTNetVersion:8d40f833 2026-03-03 QuicVersion:21ac1950 2025-11-18)"
    )


def _build_register_body(profile: AnonymousDeviceProfile, now_ms: int) -> bytes:
    d = profile.device
    header = {
        "display_name": "红果免费短剧",
        "update_version_code": 73932,
        "manifest_version_code": 73932,
        "app_version_minor": VERSION_NAME,
        "aid": 8662,
        "channel": d["channel"],
        "package": PACKAGE,
        "app_version": VERSION_NAME,
        "version_code": 73932,
        "os": "Android",
        "os_version": d["os_version"],
        "os_api": d["os_api"],
        "device_model": d["model"],
        "device_brand": d["brand"],
        "device_manufacturer": d["brand"],
        "cpu_abi": "arm64-v8a",
        "language": "zh",
        "timezone": 8,
        "access": "wifi",
        "region": "CN",
        "tz_name": "Asia/Shanghai",
        "tz_offset": 28800,
        "cdid": profile.cdid,
        "openudid": profile.openudid,
        "clientudid": profile.clientudid,
        "ipv6_list": [],
        "sim_serial_number": [],
        "oaid": {
            "req_id": profile.oaid,
            "hw_id_version_code": "0",
            "take_ms": "6",
            "is_track_limited": "false",
            "query_times": "1",
            "id": profile.oaid,
            "time": str(now_ms - 200),
        },
        "oaid_may_support": True,
        "req_id": profile.req_id,
        "device_platform": DEVICE_PLATFORM,
        "guest_mode": 0,
        "is_system_app": 0,
        "sdk_flavor": "china",
        "device_id": "0",
        "install_id": "0",
    }
    ordered_header = {k: header[k] for k in _BOOTSTRAP_HEADER_ORDER if k in header}
    payload = (
        '{"magic_tag":"ss_app_log","header":'
        + json.dumps(ordered_header, ensure_ascii=False, separators=(",", ":"))
        + f',"_gen_time":{now_ms}}}'
    ).encode("utf-8")
    return tt_encrypt(gzip.compress(payload))


def _device_query_pairs(profile: AnonymousDeviceProfile) -> List[Tuple[str, str]]:
    d = profile.device
    return [
        ("iid", profile.install_id),
        ("device_id", profile.device_id),
        ("ac", "wifi"),
        ("channel", str(d["channel"])),
        ("aid", AID),
        ("app_name", APP_NAME),
        ("version_code", VERSION_CODE),
        ("version_name", VERSION_NAME),
        ("device_platform", DEVICE_PLATFORM),
        ("os", "android"),
        ("ssmix", "a"),
        ("device_type", str(d["model"])),
        ("device_brand", str(d["brand"])),
        ("language", "zh"),
        ("os_api", str(d["os_api"])),
        ("os_version", str(d["os_version"])),
        ("manifest_version_code", VERSION_CODE),
        ("resolution", str(d["resolution"])),
        ("dpi", str(d["dpi"])),
        ("update_version_code", VERSION_CODE),
        ("cdid", profile.cdid),
        ("openudid", profile.openudid),
    ]


def _playback_model_body(episode_id: str) -> bytes:
    payload = {
        "video_id": str(episode_id),
        "biz_param": {
            "video_id_type": 0,
            "need_all_video_definition": True,
            "video_platform": 3,
        },
    }
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


def _playback_v5_pairs(profile: AnonymousDeviceProfile) -> List[Tuple[str, str]]:
    d = profile.device
    kind, pad = ("pad", "1") if d.get("pad") else ("phone", "0")
    version = str(PLAYBACK_VERSION_CODE)
    return [
        ("device_platform", DEVICE_PLATFORM),
        ("os", "android"),
        ("ssmix", "a"),
        ("_rticket", ""),
        ("cdid", profile.cdid),
        ("channel", str(d["channel"])),
        ("aid", AID),
        ("app_name", APP_NAME),
        ("version_code", version),
        ("version_name", PLAYBACK_VERSION_NAME),
        ("manifest_version_code", version),
        ("update_version_code", version),
        ("resolution", str(d["resolution"])),
        ("dpi", str(d["dpi"])),
        ("device_type", str(d["model"])),
        ("device_brand", str(d["brand"])),
        ("language", "zh"),
        ("os_api", str(d["os_api"])),
        ("os_version", str(d["os_version"])),
        ("ac", "wifi"),
        ("host_abi", "arm64-v8a"),
        ("dragon_device_type", kind),
        ("pv_player", version),
        ("compliance_status", "0"),
        ("need_personal_recommend", "1"),
        ("player_so_load", "1"),
        ("is_android_pad_screen", pad),
        ("iid", profile.install_id),
        ("device_id", profile.device_id),
    ]


def _playback_v5_body(episode_id: str) -> bytes:
    payload = {
        "biz_param": {
            "detail_page_version": 0,
            "device_level": 1,
            "disable_digg_stat": False,
            "disable_video_relate_book": False,
            "need_all_video_definition": True,
            "need_mp4_align": False,
            "use_os_player": False,
            "use_server_dns": False,
            "video_platform": 1024,
        },
        "mixed_video_id_map": {"1004": [episode_id]},
        "dr_scene": "player",
    }
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return gzip.compress(raw)


def derive_spade_key(spade_a: str) -> Optional[str]:
    """Recover lowercase hex AES CENC content key from encrypt_info.spade_a."""
    if not spade_a or not isinstance(spade_a, str):
        return None
    try:
        raw = base64.b64decode(spade_a.strip())
    except Exception:
        return None
    if len(raw) < 4:
        return None
    marker = raw[0] ^ raw[1] ^ raw[2]
    prefix_len = marker - 0x30
    out_len = len(raw) - marker + 0x2F
    if prefix_len < 1 or prefix_len > len(raw) or out_len < 2 or 1 + out_len > len(raw):
        return None
    tail = len(raw) - prefix_len
    if tail - 2 < 0 or tail > len(raw):
        return None

    b16, b14 = raw[tail - 2], raw[tail - 1]
    tag = bytes(b14 ^ b16 ^ raw[tail + i] for i in range(prefix_len))
    tag_text = tag.decode("ascii", errors="ignore")
    v2 = tag_text.startswith(("app_v2", "web_v2"))

    buf = bytearray(raw[1:1 + out_len])
    if v2:
        last = len(buf) - 1
        i = 0
        while i + 1 < len(buf):
            buf[i], buf[i + 1] = buf[i + 1], buf[i]
            if i == last - 2:
                break
            i += 2

    prev, cur = 0x55, 0xFA
    for i in range(len(buf)):
        b = buf[i]
        term = (-(0x15 + bin(i).count("1"))) & 0xFF
        if i % 2 == 0:
            buf[i] = (((cur ^ b) - prev + term) if v2 else (term + (cur ^ b))) & 0xFF
            cur = b
        else:
            buf[i] = (((prev ^ b) - prev + term) if v2 else (term + (prev ^ b))) & 0xFF
            prev = b

    first_ch = chr(buf[0])
    if first_ch not in "0123456789abcdefABCDEF":
        return None
    ver_len = int(first_ch, 16)
    if ver_len < 1 or ver_len >= out_len:
        return None
    hex_key = bytes(buf[1:out_len - ver_len]).decode("ascii", errors="ignore").lower()
    if not hex_key or len(hex_key) % 2 != 0 or any(c not in "0123456789abcdef" for c in hex_key):
        return None
    return hex_key


def _series_detail_body(series_id: str) -> bytes:
    payload = {
        "series_id": str(series_id),
        "biz_param": {
            "caller_scene": "single_col",
            "detail_page_version": 0,
            "from_video_id": "",
            "need_all_video_definition": False,
            "need_mp4_align": False,
            "source": 4,
            "video_id_type": 1,
        },
    }
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


def parse_playback_response(raw_json: Dict[str, Any], episode_id: str) -> Optional[Dict[str, Any]]:
    """Extract best playable stream URL and metadata from playback JSON."""
    code = str(raw_json.get("code", "0"))
    if code and code != "0":
        return None
    data = raw_json.get("data")
    if not isinstance(data, dict):
        return None

    entry = data.get("1004") if isinstance(data.get("1004"), dict) else data
    if "video_model" not in entry:
        ep_entry = entry.get(str(episode_id))
        if not isinstance(ep_entry, dict):
            return None
        entry = ep_entry

    vm_raw = entry.get("video_model")
    if isinstance(vm_raw, str):
        try:
            vm = json.loads(vm_raw)
        except ValueError:
            return None
    elif isinstance(vm_raw, dict):
        vm = vm_raw
    else:
        return None

    key_seed = str(vm.get("key_seed") or "")
    video_list = vm.get("video_list")
    items: List[Dict[str, Any]] = []
    if isinstance(video_list, dict):
        items = [v for v in video_list.values() if isinstance(v, dict)]
    elif isinstance(video_list, list):
        items = [v for v in video_list if isinstance(v, dict)]

    streams: List[Dict[str, Any]] = []
    for item in items:
        meta = item.get("video_meta") if isinstance(item.get("video_meta"), dict) else {}
        enc = item.get("encrypt_info") if isinstance(item.get("encrypt_info"), dict) else {}
        main_url = decode_playback_url(str(item.get("main_url") or ""), key_seed)
        backup_url = decode_playback_url(
            str(item.get("backup_url_1") or item.get("backup_url") or ""), key_seed
        )
        url = main_url or backup_url
        if not url:
            continue
        spade_a = str(enc.get("spade_a") or item.get("spade_a") or "").strip()
        is_encrypted = bool(enc.get("encrypt")) or bool(spade_a)
        codec = str(meta.get("codec_type") or item.get("codec_type") or "").lower()
        width = int(meta.get("vwidth") or item.get("vwidth") or 0)
        height = int(meta.get("vheight") or item.get("vheight") or 0)
        bitrate = int(meta.get("bitrate") or item.get("bitrate") or 0)
        definition = str(meta.get("definition") or item.get("definition") or "")
        streams.append({
            "url": url,
            "backup_url": backup_url,
            "definition": definition,
            "codec": codec,
            "width": width,
            "height": height,
            "bitrate": bitrate,
            "protected": is_encrypted,
            "spade_a": spade_a,
        })

    if not streams:
        return None

    # Prefer non-DRM streams, then non-bytevc2 (h264/bytevc1), then highest resolution/bitrate
    unprotected = [s for s in streams if not s["protected"]]
    candidates = unprotected or streams

    def _score(s: Dict[str, Any]) -> Tuple[int, int, int, int]:
        not_vc2 = 1 if "bytevc2" not in s["codec"] else 0
        is_h264 = 1 if "h264" in s["codec"] or "avc" in s["codec"] else 0
        min_dim = min(s["width"], s["height"]) if s["width"] and s["height"] else max(s["width"], s["height"])
        return (not_vc2, min_dim, is_h264, s["bitrate"])

    best = max(candidates, key=_score)
    content_key = derive_spade_key(best["spade_a"]) if best["protected"] and best["spade_a"] else None
    return {
        "video_url": best["url"],
        "definition": best["definition"],
        "codec": best["codec"],
        "width": best["width"],
        "height": best["height"],
        "duration": vm.get("video_duration"),
        "protected": best["protected"],
        "content_key": content_key,
        "streams": streams,
    }


def _default_cache_path() -> Path:
    root = Path(__file__).resolve().parents[2]
    return root / "data" / "hongguo_device.json"


class HongguoProtocolClient:
    """Thread-safe anonymous Hongguo App protocol client with device profile cache."""

    def __init__(self, cache_path: Optional[Path] = None, timeout: int = 10):
        self._lock = threading.Lock()
        self._profile: Optional[AnonymousDeviceProfile] = None
        self._cache_path = cache_path or _default_cache_path()
        self._timeout = timeout

    def _load_cached_profile(self) -> Optional[AnonymousDeviceProfile]:
        if self._profile and self._profile.is_ready():
            return self._profile
        try:
            if self._cache_path.is_file():
                raw = json.loads(self._cache_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    profile = AnonymousDeviceProfile.from_dict(raw)
                    if profile.is_ready():
                        self._profile = profile
                        return profile
        except Exception as exc:
            logger.debug(f"Failed to load cached Hongguo device profile: {exc}")
        return None

    def _save_cached_profile(self, profile: AnonymousDeviceProfile) -> None:
        self._profile = profile
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._cache_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(profile.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self._cache_path)
        except Exception as exc:
            logger.debug(f"Failed to persist Hongguo device profile (using memory cache): {exc}")

    def _reset_profile(self) -> None:
        self._profile = None
        try:
            if self._cache_path.is_file():
                self._cache_path.unlink()
        except Exception:
            pass

    def _ensure_profile(self, session: requests.Session, force_new: bool = False) -> AnonymousDeviceProfile:
        with self._lock:
            if not force_new:
                cached = self._load_cached_profile()
                if cached is not None:
                    return cached
            else:
                self._reset_profile()

            profile = AnonymousDeviceProfile.generate()
            now_ms = int(time.time() * 1000)
            body = _build_register_body(profile, now_ms)
            url = f"{REGISTER_ORIGIN}{PATH_REGISTER}?req_id={profile.req_id}&tt_data=a"
            headers = {
                "User-Agent": _user_agent(profile.device, VERSION_CODE),
                "Content-Type": "application/octet-stream;tt-data=a",
                "Accept": "application/json",
                "Accept-Encoding": "gzip",
                "log-encode-type": "gzip",
                "sdk-version": "2",
                "passport-sdk-version": "5051452",
                "x-vc-bdturing-sdk-version": "4.0.3.cn",
                "x-ss-dp": AID,
                "X-SS-STUB": _md5_raw(body).hex().upper(),
            }
            resp = session.post(url, data=body, headers=headers, timeout=self._timeout)
            resp.raise_for_status()
            payload = resp.json()
            did = str(payload.get("device_id_str") or payload.get("device_id") or "")
            iid = str(payload.get("install_id_str") or payload.get("install_id") or "")
            if not did or did == "0" or not iid or iid == "0":
                raise RuntimeError(f"Hongguo device registration returned empty identity: {payload}")
            profile.device_id = did
            profile.install_id = iid
            profile.ttreq = resp.cookies.get("ttreq", "") or session.cookies.get("ttreq", "")
            profile.store_region = resp.cookies.get("store-region", "") or "cn-hl"
            profile.store_region_src = resp.cookies.get("store-region-src", "") or "did"
            self._save_cached_profile(profile)
            return profile

    def resolve_playback(
        self,
        episode_id: str,
        session: Optional[requests.Session] = None,
    ) -> Optional[Dict[str, Any]]:
        """Fetch full episode playback info via signed Hongguo App video_model/v1 API."""
        ep = str(episode_id or "").strip()
        if not ep.isdigit() or len(ep) < 4:
            return None

        sess = session or requests.Session()
        body = _playback_model_body(ep)

        for device_attempt in range(2):
            try:
                profile = self._ensure_profile(sess, force_new=(device_attempt > 0))
            except Exception as exc:
                logger.warning(f"红果匿名设备注册失败: {exc}")
                return None

            now_ms = int(time.time() * 1000)
            query, sign_headers = sign_playback_model_post(
                _device_query_pairs(profile), now_ms, profile.device_id, body
            )
            req_id = f"{now_ms}-{secrets.randbelow(0x7FFFFFFF)}"
            cookie_str = (
                f"passport_csrf_token=; passport_csrf_token_default=; "
                f"store-region={profile.store_region}; store-region-src={profile.store_region_src}; "
                f"install_id={profile.install_id}; ttreq={profile.ttreq}"
            )
            headers = {
                **sign_headers,
                "User-Agent": _user_agent(profile.device, VERSION_CODE),
                "Accept-Encoding": "gzip",
                "x-ss-dp": AID,
                "lc": "101",
                "x-reading-request": req_id,
                "Cookie": cookie_str,
            }
            url = f"{API_ORIGIN}{PATH_PLAYBACK_MODEL}?{query}"
            try:
                resp = sess.post(url, data=body, headers=headers, timeout=self._timeout)
            except Exception as exc:
                logger.warning(f"红果播放接口请求失败(ep={ep}): {exc}")
                return None

            if resp.status_code != 200 or not resp.content.strip():
                logger.warning(
                    f"红果播放接口返回异常(ep={ep}, status={resp.status_code}, bytes={len(resp.content)}), "
                    f"attempt={device_attempt + 1}"
                )
                continue

            try:
                raw_json = resp.json()
            except ValueError as exc:
                logger.warning(f"红果播放接口响应非 JSON(ep={ep}): {exc}")
                return None

            base_resp = raw_json.get("BaseResp") if isinstance(raw_json, dict) else None
            if isinstance(base_resp, dict) and base_resp.get("StatusCode") not in (None, 0):
                logger.warning(f"红果播放接口拒绝设备(ep={ep}, status={base_resp.get('StatusCode')}), 重试注册")
                continue

            parsed = parse_playback_response(raw_json, ep)
            if parsed and parsed.get("video_url"):
                return parsed
            logger.warning(f"红果播放接口未解析出有效播放流(ep={ep})")
            return None

        return None


    def resolve_series_detail(
        self,
        series_id: str,
        session: Optional[requests.Session] = None,
    ) -> Optional[Dict[str, Any]]:
        """Fetch series metadata and ordered episode IDs via signed App video_detail/v1 API."""
        sid = str(series_id or "").strip()
        if not sid.isdigit() or len(sid) < 4:
            return None

        sess = session or requests.Session()
        body = _series_detail_body(sid)

        for device_attempt in range(2):
            try:
                profile = self._ensure_profile(sess, force_new=(device_attempt > 0))
            except Exception as exc:
                logger.warning(f"红果剧集详情匿名设备注册失败: {exc}")
                return None

            now_ms = int(time.time() * 1000)
            query, sign_headers = sign_playback_model_post(
                _device_query_pairs(profile), now_ms, profile.device_id, body
            )
            req_id = f"{now_ms}-{secrets.randbelow(0x7FFFFFFF)}"
            cookie_str = (
                f"passport_csrf_token=; passport_csrf_token_default=; "
                f"store-region={profile.store_region}; store-region-src={profile.store_region_src}; "
                f"install_id={profile.install_id}; ttreq={profile.ttreq}"
            )
            headers = {
                **sign_headers,
                "User-Agent": _user_agent(profile.device, VERSION_CODE),
                "Accept-Encoding": "gzip",
                "x-ss-dp": AID,
                "lc": "101",
                "x-reading-request": req_id,
                "Cookie": cookie_str,
            }
            url = f"{API_ORIGIN}{PATH_SERIES}?{query}"
            try:
                resp = sess.post(url, data=body, headers=headers, timeout=self._timeout)
            except Exception as exc:
                logger.warning(f"红果剧集详情接口请求失败(sid={sid}): {exc}")
                return None

            if resp.status_code != 200 or not resp.content.strip():
                continue

            try:
                raw_json = resp.json()
            except ValueError:
                return None

            base_resp = raw_json.get("BaseResp") if isinstance(raw_json, dict) else None
            if isinstance(base_resp, dict) and base_resp.get("StatusCode") not in (None, 0):
                continue

            data = raw_json.get("data") if isinstance(raw_json, dict) else None
            if not isinstance(data, dict):
                return None
            info = data.get("video_data") if isinstance(data.get("video_data"), dict) else data
            title = str(
                info.get("series_name") or info.get("title") or info.get("book_name") or ""
            ).strip()
            cover = str(
                info.get("series_cover") or info.get("thumb_url") or info.get("cover_url") or ""
            ).strip()
            raw_eps = info.get("video_list") or data.get("video_list") or []
            episode_ids: List[str] = []
            episode_titles: Dict[str, str] = {}
            if isinstance(raw_eps, list):
                for ep in raw_eps:
                    if not isinstance(ep, dict):
                        continue
                    eid = str(ep.get("vid") or ep.get("video_id") or ep.get("item_id") or "").strip()
                    if eid.isdigit():
                        episode_ids.append(eid)
                        ep_title = str(ep.get("title") or ep.get("episode_title") or "").strip()
                        if ep_title:
                            episode_titles[eid] = ep_title
            if title or cover or episode_ids:
                return {
                    "series_id": sid,
                    "title": title,
                    "cover_url": cover,
                    "episode_ids": episode_ids,
                    "episode_titles": episode_titles,
                }
            return None

        return None

    def resolve_public_fallback(
        self,
        series_id: str,
        episode_index: int = 0,
        session: Optional[requests.Session] = None,
    ) -> Optional[Dict[str, Any]]:
        """Fetch unencrypted full MP4 & metadata via hongguoduanju.com detail + v1_ fallback-play-info."""
        sid = str(series_id or "").strip()
        if not sid.isdigit() or len(sid) < 4:
            return None

        sess = session or requests.Session()
        web_headers = {"User-Agent": WEB_UA, "Referer": f"{SITE_ORIGIN}/"}
        try:
            detail_resp = sess.get(
                f"{SITE_ORIGIN}/detail?series_id={sid}",
                headers=web_headers,
                timeout=self._timeout,
            )
            if detail_resp.status_code != 200:
                return None
            html = detail_resp.text
        except Exception as exc:
            logger.debug(f"官网详情页请求失败(sid={sid}): {exc}")
            return None

        m_name = re.search(r'"series_name"\s*:\s*"([^"]+)"', html)
        m_cover = re.search(r'"series_cover"\s*:\s*"(https[^"]+)"', html)
        title = m_name.group(1).strip() if m_name else ""
        cover = (
            m_cover.group(1).replace(r"\u002F", "/").replace("\\/", "/").replace(r"\u0026", "&")
            if m_cover
            else ""
        )

        # Extract ordered unique v1_ tokens from vid_list (or page)
        v1_tokens: List[str] = []
        m_vlist = re.search(r'"vid_list"\s*:\s*\[([^\]]+)\]', html)
        if m_vlist:
            v1_tokens = re.findall(r'"(v\d+_[A-Za-z0-9_-]{8,128})"', m_vlist.group(1))
        if not v1_tokens:
            v1_tokens = list(dict.fromkeys(re.findall(r'v1_[A-Za-z0-9_-]{10,64}', html)))

        video_url = None
        if 0 <= episode_index < len(v1_tokens):
            token = v1_tokens[episode_index]
            try:
                fb_resp = sess.post(
                    PUBLIC_FALLBACK_PLAY_URL,
                    json={"item_id": token},
                    headers={
                        **web_headers,
                        "Accept": "application/json",
                        "Content-Type": "application/json",
                    },
                    timeout=self._timeout,
                )
                if fb_resp.status_code == 200:
                    fb_json = fb_resp.json()
                    cand = str(fb_json.get("main_url") or fb_json.get("backup_url") or "").strip()
                    if cand.startswith(("https://", "http://")):
                        video_url = cand
            except Exception as exc:
                logger.debug(f"官网公开兜底接口请求失败(sid={sid}, idx={episode_index}): {exc}")

        if not (title or cover or video_url):
            return None
        return {
            "title": title,
            "cover_url": cover,
            "video_url": video_url,
            "protected": False,
        }


_DEFAULT_CLIENT = HongguoProtocolClient()


def resolve_hongguo_playback(
    episode_id: str,
    session: Optional[requests.Session] = None,
) -> Optional[Dict[str, Any]]:
    """Module-level helper using the shared cached anonymous device client."""
    return _DEFAULT_CLIENT.resolve_playback(episode_id, session=session)


def resolve_hongguo_series(
    series_id: str,
    session: Optional[requests.Session] = None,
) -> Optional[Dict[str, Any]]:
    """Module-level helper for series metadata & ordered episode IDs."""
    return _DEFAULT_CLIENT.resolve_series_detail(series_id, session=session)


def resolve_hongguo_public_fallback(
    series_id: str,
    episode_index: int = 0,
    session: Optional[requests.Session] = None,
) -> Optional[Dict[str, Any]]:
    """Module-level helper for hongguoduanju.com v1_ unencrypted fallback."""
    return _DEFAULT_CLIENT.resolve_public_fallback(series_id, episode_index, session=session)
