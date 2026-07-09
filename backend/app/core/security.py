"""游客 token：不透明 gt_ 随机串；服务端只存 sha256(SECRET_SALT + token)。

api-contract §1.3：token 形态 = `gt_` + 32 字节 CSPRNG base64url（共 46 字符），
不是 JWT；原文只在签发响应出现一次。
"""
from __future__ import annotations

import base64
import hashlib
import secrets

from app.core.config import get_settings

TOKEN_PREFIX = "gt_"


def new_guest_token() -> str:
    raw = secrets.token_bytes(32)
    return TOKEN_PREFIX + base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def hash_token(token: str) -> str:
    """sha256(SECRET_SALT + token) hex，落 guest_identities.guest_token_hash。"""
    salt = get_settings().secret_salt
    return hashlib.sha256((salt + token).encode("utf-8")).hexdigest()


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
