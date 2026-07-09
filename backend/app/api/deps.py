"""API 依赖：get_current_user（Bearer 游客 token）与战局归属校验。

api-contract §1.3：
- token 形态 `gt_` 不透明随机串，服务端只存 sha256(SECRET_SALT + token)。
- 归属校验：凡路径含 {session_id} 的端点，不匹配与不存在一律 404
  SESSION_NOT_FOUND（不区分 403，防归属探测）。
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Annotated

import sqlalchemy as sa
from fastapi import Depends, Path, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import errors as ec
from app.core.database import get_db
from app.core.errors import ApiError
from app.core.security import TOKEN_PREFIX, hash_token
from app.models.enums import UserStatus
from app.models.session import GameSession
from app.models.user import GuestIdentity, User

_LAST_SEEN_THROTTLE = timedelta(seconds=60)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _cmp_now(dt: datetime) -> datetime:
    """aware/naive 兼容比较基准（sqlite 测试库返回 naive datetime）。"""
    return _utcnow() if dt.tzinfo is not None else datetime.utcnow()


async def get_current_user(
    request: Request, db: Annotated[AsyncSession, Depends(get_db)]
) -> User:
    authorization = request.headers.get("Authorization")
    if not authorization:
        raise ApiError(ec.AUTH_MISSING_TOKEN, "缺少 Authorization 头。", 401)
    scheme, _, token = authorization.partition(" ")
    if scheme != "Bearer" or not token.startswith(TOKEN_PREFIX):
        raise ApiError(ec.AUTH_INVALID_TOKEN, "无效的访问令牌。", 401)

    row = (
        await db.execute(
            sa.select(GuestIdentity, User)
            .join(User, User.id == GuestIdentity.user_id)
            .where(GuestIdentity.guest_token_hash == hash_token(token))
        )
    ).first()
    if row is None:
        raise ApiError(ec.AUTH_INVALID_TOKEN, "无效的访问令牌。", 401)
    identity, user = row

    if identity.expires_at is not None and identity.expires_at <= _cmp_now(identity.expires_at):
        raise ApiError(
            ec.AUTH_TOKEN_EXPIRED,
            "访问令牌已过期。",
            401,
            {"expired_at": identity.expires_at.isoformat()},
        )
    if user.status in (UserStatus.BANNED, UserStatus.DELETED):
        raise ApiError(ec.AUTH_USER_BANNED, "账号不可用。", 403)

    # 节流更新 last_seen_at（≥60s 才写一次，避免读路径写放大）
    now = _cmp_now(identity.last_seen_at)
    if now - identity.last_seen_at >= _LAST_SEEN_THROTTLE:
        identity.last_seen_at = now
        await db.flush()

    request.state.current_user = user
    return user


async def get_owned_session(
    session_id: Annotated[uuid.UUID, Path()],
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> GameSession:
    """归属校验：不存在或不属于当前用户一律 404 SESSION_NOT_FOUND。"""
    session = await db.scalar(
        sa.select(GameSession).where(
            GameSession.id == session_id, GameSession.user_id == user.id
        )
    )
    if session is None:
        raise ApiError(ec.SESSION_NOT_FOUND, "战局不存在。", 404)
    return session


CurrentUser = Annotated[User, Depends(get_current_user)]
OwnedSession = Annotated[GameSession, Depends(get_owned_session)]
Db = Annotated[AsyncSession, Depends(get_db)]
