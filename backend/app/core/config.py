"""应用配置：pydantic-settings，从项目根 .env 读取（backend/.env 可覆盖）。

纪律（mvp-build-spec §6.5）：本机 clash 代理会切断 60s+ 长请求，
DeepSeek/DashScope 均为国内端点直连更稳 → 启动时 pop 掉进程内代理变量。
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# 本机代理规避（只影响本进程）
os.environ.pop("HTTP_PROXY", None)
os.environ.pop("HTTPS_PROXY", None)
os.environ.pop("http_proxy", None)
os.environ.pop("https_proxy", None)

_BACKEND_DIR = Path(__file__).resolve().parents[2]   # backend/
_REPO_ROOT = _BACKEND_DIR.parent                     # filpbook/


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # 后者优先：backend/.env 覆盖项目根 .env；环境变量最优先
        env_file=(str(_REPO_ROOT / ".env"), str(_BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- 数据库 / Redis（conventions §7：宿主 5433/6380） ---
    database_url: str = (
        "postgresql+asyncpg://siduchishui:siduchishui_dev@localhost:5433/siduchishui"
    )
    sync_database_url: str | None = None  # alembic 用；缺省由 database_url 推导
    redis_url: str = "redis://localhost:6380/0"
    celery_broker_url: str = "redis://localhost:6380/1"
    celery_result_backend: str = "redis://localhost:6380/2"
    celery_task_always_eager: bool = True  # 开发/测试默认 eager；起真 worker 时设 0

    # --- LLM（M1 默认 mock；接真 key 只改 .env，代码零改动） ---
    llm_mode: str = "mock"  # mock | real
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    qwen_api_key: str = ""
    qwen_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"

    # --- 应用 ---
    app_env: str = "dev"  # dev | prod
    secret_salt: str = "dev_salt_change_me"
    cors_origins: str = "http://localhost:5173"
    public_build: bool = False

    @property
    def sync_dsn(self) -> str:
        """alembic / 同步脚本用的 DSN。"""
        if self.sync_database_url:
            return self.sync_database_url
        return self.database_url.replace("+asyncpg", "+psycopg2")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
