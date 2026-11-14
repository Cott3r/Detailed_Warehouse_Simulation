"""FastAPI application factory with lifespan management, CORS, and router registration."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from warehouse_sim.backend.routes import api_router
from warehouse_sim.backend.runtime import RunnerRegistry
from warehouse_sim.backend.websocket import ws_router


def create_app(
    db_url: str | Path | None = None,
    config_dir: Path | None = None,
) -> FastAPI:
    """Creates and configures the FastAPI application with lifespan management, CORS, and routers."""
    registry = RunnerRegistry(db_url=db_url, config_dir=config_dir)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.registry = registry
        yield
        registry.shutdown()

    app = FastAPI(
        title="Detailed Warehouse Digital Twin API",
        version="2.0.0",
        lifespan=lifespan,
    )

    # Attach registry to app.state immediately
    app.state.registry = registry

    origins = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router)
    app.include_router(ws_router)

    @app.get("/api/health")
    async def health_check() -> dict[str, str]:
        """Health check endpoint for container probes and load balancers."""
        return {"status": "ok", "version": "2.0.0"}

    return app


app = create_app()

__all__ = ["create_app", "app"]
