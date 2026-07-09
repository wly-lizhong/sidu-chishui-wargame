"""POST /api/auth/guest —— 签发游客身份（api-contract §2.1.1，鉴权豁免端点）。"""
from __future__ import annotations

from datetime import datetime, time, timedelta, timezone

from fastapi import APIRouter

from app.api.deps import Db
from app.core.security import new_guest_token, hash_token, sha256_hex
from app.models.user import GuestIdentity, User, UserQuota, UserSettings
from app.schemas.common import GuestAuthIn, GuestAuthOut, UserOut

router = APIRouter(tags=["auth"])

_BEIJING = timezone(timedelta(hours=8))


def next_beijing_midnight() -> datetime:
    """配额重置时刻：北京时间下一个 00:00（data-model §2.4）。"""
    now_bj = datetime.now(_BEIJING)
    next_day = (now_bj + timedelta(days=1)).date()
    return datetime.combine(next_day, time(0, 0), tzinfo=_BEIJING).astimezone(timezone.utc)


@router.post("/api/auth/guest", response_model=GuestAuthOut, status_code=201)
async def create_guest(body: GuestAuthIn, db: Db) -> GuestAuthOut:
    token = new_guest_token()
    user = User()
    db.add(user)
    await db.flush()  # 取 user.id

    db.add(
        GuestIdentity(
            user_id=user.id,
            device_hash=sha256_hex(body.device_fingerprint),
            guest_token_hash=hash_token(token),
            user_agent_summary=body.user_agent_summary,
            expires_at=None,  # MVP 长期有效（api-contract §1.3）
        )
    )
    db.add(UserSettings(user_id=user.id))
    db.add(UserQuota(user_id=user.id, resets_at=next_beijing_midnight()))
    await db.commit()
    await db.refresh(user)

    return GuestAuthOut(
        token=token,
        expires_at=None,
        user=UserOut(
            id=user.id,
            kind=user.kind.value,
            display_name=user.display_name,
            created_at=user.created_at,
        ),
    )
