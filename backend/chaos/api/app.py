"""The HTTP and WebSocket API. Run with `uvicorn chaos.api.app:app`."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout

from ..config import get_settings
from .deps import Db
from .live import hub
from .live import router as live_router
from .routes import agents, city, companies, economy, history, leaderboard, marketplace, world
from .security import GuardMiddleware

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    await hub.start()
    yield
    await hub.stop()


health = APIRouter(tags=["health"])


@health.get("/health")
def get_health(session: Db) -> dict[str, bool]:
    """200 when the API can reach the database. The worker's own health is in /api/world/status."""
    session.execute(text("select 1"))
    return {"database": True, "live_updates": hub.listening}


async def database_unavailable(_: Request, error: Exception) -> JSONResponse:
    log.error("database unavailable: %s", error)
    return JSONResponse({"detail": "The database is not reachable."}, 503, {"Retry-After": "5"})


async def invalid_request(_: Request, error: Exception) -> JSONResponse:
    """FastAPI's own answer repeats the input, which fails for values JSON cannot hold and could echo a token."""
    problems = error.errors() if isinstance(error, RequestValidationError) else []
    return JSONResponse({"detail": [{"loc": p["loc"], "msg": p["msg"], "type": p["type"]} for p in problems]}, 422)


def create_app() -> FastAPI:
    app = FastAPI(
        title="Project Chaos Theory", version="0.1.0", lifespan=lifespan,
        docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json",
        description=(
            "Observe and control Novara. Reading is public. Changes need the administrator token.\n\n"
            "`/api/live` is a WebSocket that says when to refetch: `tick`, `agents`, `world` and `resync` messages."
        ),
    )
    for router in (
        health, world.router, world.admin, companies.router, agents.router, economy.router, marketplace.router,
        history.router, leaderboard.router, city.router,
    ):
        app.include_router(router, prefix="/api")
    app.include_router(live_router)
    app.add_exception_handler(OperationalError, database_unavailable)
    app.add_exception_handler(PoolTimeout, database_unavailable)
    app.add_exception_handler(RequestValidationError, invalid_request)
    app.add_middleware(GZipMiddleware, minimum_size=2000, compresslevel=5)
    app.add_middleware(GuardMiddleware)
    app.add_middleware(
        CORSMiddleware, allow_origins=get_settings().allowed_origins, allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH"], allow_headers=["Content-Type", "Authorization"],
    )
    return app


app = create_app()
