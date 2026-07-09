"""GET /api/me —— 当前用户 + 设置 + 配额（api-contract §2.1.3）。"""
from __future__ import annotations

import sqlalchemy as sa
from fastapi import APIRouter

from app.api.deps import CurrentUser, Db
from app.models.user import UserQuota, UserSettings
from app.schemas.common import MeOut, QuotasOut, SettingsOut, UserOut

router = APIRouter(tags=["me"])


@router.get("/api/me", response_model=MeOut)
async def get_me(user: CurrentUser, db: Db) -> MeOut:
    settings = await db.scalar(sa.select(UserSettings).where(UserSettings.user_id == user.id))
    quota = await db.scalar(sa.select(UserQuota).where(UserQuota.user_id == user.id))

    ui_prefs = dict(settings.ui_prefs or {}) if settings else {}
    # theater_speed / model_quality 存于 ui_prefs 顶层键，响应中提升为一级字段
    theater_speed = ui_prefs.pop("theater_speed", "NORMAL")
    model_quality = ui_prefs.pop("model_quality", "STANDARD")

    return MeOut(
        user=UserOut(
            id=user.id,
            kind=user.kind.value,
            display_name=user.display_name,
            created_at=user.created_at,
        ),
        settings=SettingsOut(
            research_mode=bool(settings.research_mode_enabled) if settings else False,
            long_term_memory=bool(settings.memory_enabled) if settings else False,
            content_safety_level=int(settings.safety_level) if settings else 1,
            theater_speed=theater_speed,
            model_quality=model_quality,
            ui_prefs=ui_prefs,
        ),
        quotas=QuotasOut(
            daily_sessions_limit=quota.daily_sessions_limit if quota else None,
            daily_sessions_used=quota.daily_sessions_used if quota else 0,
            resets_at=quota.resets_at,
        ),
    )
