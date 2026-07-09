"""Celery 应用（technical-design §9 / mvp-build-spec §6.2）。

- broker/backend = Redis 1/2 号库（conventions §7 端口 6380）。
- Windows dev 一律 `--pool=solo`（prefork 不可用，mvp-build-spec 拍板）。
- CELERY_TASK_ALWAYS_EAGER=1（dev/test 默认）时 API 层不派 Celery，直接内联
  执行同一 service 函数（见 app/workers/dispatch.py）——task_always_eager 同步
  置位仅作双保险，防有人绕过 dispatch 直接 .delay()。
"""
from __future__ import annotations

from celery import Celery
from celery.signals import worker_process_init

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "siduchishui",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    task_always_eager=settings.celery_task_always_eager,
    task_eager_propagates=True,
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    task_acks_late=True,
    worker_prefetch_multiplier=1,
)


@worker_process_init.connect
def _configure_llm_runtime(**_kwargs) -> None:
    """真 worker 子进程各自装配 LLM runtime（LLM_MODE=real 才有实义）。

    eager 模式（dev/test）任务内联在 API 进程执行，create_app 已 configure 过，
    本 signal 不触发；prefork/solo 真 worker 进程启动时在此按 settings 装配。
    """
    from app.core.llm_setup import configure_llm_from_settings

    configure_llm_from_settings()
