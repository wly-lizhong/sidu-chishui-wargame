"""统一错误信封（api-contract §1.4/§1.5）。

任何非 2xx 响应体固定为：
{"error": {"code": "...", "message": "...", "detail": {...}, "request_id": "req_..."}}
"""
from __future__ import annotations

import secrets
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

# --- 错误码常量（api-contract §1.5 总表节选：M1 后端基础用到的） ---
AUTH_MISSING_TOKEN = "AUTH_MISSING_TOKEN"
AUTH_INVALID_TOKEN = "AUTH_INVALID_TOKEN"
AUTH_TOKEN_EXPIRED = "AUTH_TOKEN_EXPIRED"
AUTH_USER_BANNED = "AUTH_USER_BANNED"

SESSION_NOT_FOUND = "SESSION_NOT_FOUND"
SESSION_INVALID_STATE = "SESSION_INVALID_STATE"
SESSION_LOCKED = "SESSION_LOCKED"
SESSION_PAUSED = "SESSION_PAUSED"
SESSION_SCENARIO_NOT_FOUND = "SESSION_SCENARIO_NOT_FOUND"
SESSION_COUNCIL_ACTIVE = "SESSION_COUNCIL_ACTIVE"
SESSION_COUNCIL_NOT_FOUND = "SESSION_COUNCIL_NOT_FOUND"
SESSION_COUNCIL_NOT_READY = "SESSION_COUNCIL_NOT_READY"
SESSION_INTEL_NOT_FOUND = "SESSION_INTEL_NOT_FOUND"
SESSION_REPLAY_NOT_READY = "SESSION_REPLAY_NOT_READY"

ORDER_NOT_FOUND = "ORDER_NOT_FOUND"
ORDER_EMPTY = "ORDER_EMPTY"
ORDER_CAPACITY_EXCEEDED = "ORDER_CAPACITY_EXCEEDED"
ORDER_UNKNOWN_UNIT = "ORDER_UNKNOWN_UNIT"
ORDER_UNKNOWN_LOCATION = "ORDER_UNKNOWN_LOCATION"
ORDER_OUT_OF_SCOPE = "ORDER_OUT_OF_SCOPE"
ORDER_INVALID_ACTION = "ORDER_INVALID_ACTION"
ORDER_INTERVENTION_UNAVAILABLE = "ORDER_INTERVENTION_UNAVAILABLE"
ORDER_VERIFY_NOT_VERIFIABLE = "ORDER_VERIFY_NOT_VERIFIABLE"

SAFETY_INPUT_BLOCKED = "SAFETY_INPUT_BLOCKED"
SAFETY_RELIEVED = "SAFETY_RELIEVED"
SAFETY_RESEARCH_CONFIRM_REQUIRED = "SAFETY_RESEARCH_CONFIRM_REQUIRED"
SAFETY_LEVEL_FORBIDDEN = "SAFETY_LEVEL_FORBIDDEN"

RATE_LIMITED = "RATE_LIMITED"
RATE_SESSION_QUOTA = "RATE_SESSION_QUOTA"

VALIDATION_ERROR = "VALIDATION_ERROR"
VALIDATION_JSON_MALFORMED = "VALIDATION_JSON_MALFORMED"
VALIDATION_PAGINATION = "VALIDATION_PAGINATION"
VALIDATION_IDEMPOTENCY_CONFLICT = "VALIDATION_IDEMPOTENCY_CONFLICT"


class ApiError(Exception):
    """业务错误：抛出即被 handler 转为统一错误信封。"""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        detail: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.detail = detail or {}


def _request_id(request: Request) -> str:
    rid = getattr(request.state, "request_id", None)
    if rid:
        return rid
    return request.headers.get("X-Request-Id") or f"req_{secrets.token_hex(8)}"


def _envelope(request: Request, code: str, message: str, detail: Any, status_code: int) -> JSONResponse:
    rid = _request_id(request)
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message, "detail": detail, "request_id": rid}},
        headers={"X-Request-Id": rid},
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError) -> JSONResponse:
        return _envelope(request, exc.code, exc.message, exc.detail, exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {"loc": list(e.get("loc", [])), "msg": str(e.get("msg", "")), "type": str(e.get("type", ""))}
            for e in exc.errors()
        ]
        return _envelope(request, VALIDATION_ERROR, "请求字段校验失败。", {"errors": errors}, 422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        # 兜底：未走 ApiError 的 HTTPException 也包成信封
        code = {401: AUTH_MISSING_TOKEN, 404: "NOT_FOUND"}.get(exc.status_code, f"HTTP_{exc.status_code}")
        return _envelope(request, code, str(exc.detail), {}, exc.status_code)
