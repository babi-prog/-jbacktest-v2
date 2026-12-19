"""API error types and exception handlers with the ``{detail, code}`` shape."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.engine.errors import OrderRejected, SessionFinished


class ApiError(Exception):
    """An expected HTTP error carrying a stable machine-readable code."""

    def __init__(self, status_code: int, detail: str, code: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.code = code


def _payload(detail: str, code: str) -> dict[str, str]:
    return {"detail": detail, "code": code}


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=_payload(exc.detail, exc.code))

    @app.exception_handler(KeyError)
    async def _key_error(_request: Request, exc: KeyError) -> JSONResponse:
        return JSONResponse(
            status_code=404, content=_payload(f"not found: {exc.args[0]!r}", "not_found")
        )

    @app.exception_handler(OrderRejected)
    async def _order_rejected(_request: Request, exc: OrderRejected) -> JSONResponse:
        return JSONResponse(status_code=400, content=_payload(exc.reason, exc.reason))

    @app.exception_handler(SessionFinished)
    async def _session_finished(_request: Request, exc: SessionFinished) -> JSONResponse:
        return JSONResponse(
            status_code=409, content=_payload("session finished", "session_finished")
        )

    @app.exception_handler(ValueError)
    async def _value_error(_request: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse(status_code=400, content=_payload(str(exc), "invalid_request"))

    @app.exception_handler(RequestValidationError)
    async def _validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        detail = "; ".join(
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in exc.errors()
        )
        return JSONResponse(
            status_code=422, content=_payload(detail or "validation error", "validation_error")
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        code = "not_found" if exc.status_code == 404 else "http_error"
        return JSONResponse(status_code=exc.status_code, content=_payload(detail, code))
