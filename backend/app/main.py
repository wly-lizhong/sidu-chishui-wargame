"""FastAPI 入口：CORS、X-Request-Id、错误信封、路由挂载（mvp-build-spec §4/B1）。"""
from __future__ import annotations

import secrets

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api import api_router
from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.core.llm_setup import configure_llm_from_settings


def create_app() -> FastAPI:
    settings = get_settings()
    # LLM runtime 装配（一次）：mock 档与缺省行为等价；real 档缺双 key 时启动即抛
    configure_llm_from_settings(settings)
    app = FastAPI(
        title="四渡赤水：统帅席 API",
        version="0.1.0",
        description=(
            "一渡赤水 MVP 后端。所有 AI 台词均为剧情化演绎，非史实原话；"
            "沙盘为历史战役艺术化沙盘，非测绘导航地图。"
        ),
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type", "X-Request-Id", "Idempotency-Key"],
    )

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        rid = request.headers.get("X-Request-Id") or f"req_{secrets.token_hex(8)}"
        request.state.request_id = rid[:64]
        response = await call_next(request)
        response.headers.setdefault("X-Request-Id", request.state.request_id)
        return response

    install_error_handlers(app)
    app.include_router(api_router)

    from app.ws.routes import router as ws_router

    app.include_router(ws_router)
    return app


app = create_app()
