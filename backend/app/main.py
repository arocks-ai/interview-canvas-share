from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.errors import APIError
from app.models.domain import ErrorResponse
from app.routers import auth, canvas, guest_links, participants, realtime, sessions
from app.store.sqlalchemy_store import DatabaseStore


def create_app(
    store: Optional[DatabaseStore] = None,
    *,
    database_url: Optional[str] = None,
    seed: bool = True,
) -> FastAPI:
    owned_store = store is None
    active_store = store if store is not None else DatabaseStore(database_url=database_url, seed=seed)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            if owned_store:
                active_store.dispose()

    app = FastAPI(
        title="SysDesignLive Backend API",
        version="1.0.0",
        description="Collaborative System Design Interview Canvas Backend",
        lifespan=lifespan,
    )

    app.state.store = active_store

    cors_origins_env = os.environ.get("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    allowed_origins = [o.strip() for o in cors_origins_env.split(",") if o.strip()]

    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(APIError)
    async def api_error_handler(_request: Request, exc: APIError) -> JSONResponse:
        body = ErrorResponse(
            code=exc.code,
            message=exc.message,
            correlation_id=exc.correlation_id,
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=body.model_dump(exclude_none=True),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        first_err = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(part) for part in first_err.get("loc", []))
        msg = first_err.get("msg", "Invalid request payload.")
        body = ErrorResponse(
            code="VALIDATION_ERROR",
            message=f"{loc}: {msg}" if loc else msg,
        )
        return JSONResponse(status_code=400, content=body.model_dump(exclude_none=True))

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        body = ErrorResponse(
            code=f"HTTP_{exc.status_code}",
            message=str(exc.detail),
        )
        return JSONResponse(status_code=exc.status_code, content=body.model_dump(exclude_none=True))

    app.include_router(auth.router)
    app.include_router(sessions.router)
    app.include_router(guest_links.router)
    app.include_router(participants.router)
    app.include_router(canvas.router)
    app.include_router(realtime.router)

    @app.get("/health", tags=["Health"])
    def healthcheck() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
