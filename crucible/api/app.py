"""FastAPI application factory for Crucible Service API and Console UI."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, Request, Response
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from crucible import __version__ as crucible_version
from crucible.api import (
    routes_analysis,
    routes_env,
    routes_models,
    routes_reports,
    routes_results,
    routes_runs,
    routes_studies,
)
from crucible.registry import load_plugins
from crucible.service import ServiceContext, ServiceError
from crucible.service.worker import RunWorkerManager

_PLACEHOLDER_PATH = Path(__file__).with_name("placeholder.html")
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}
_MUTATING_METHODS = {"POST", "PUT", "DELETE", "PATCH"}


def create_app(
    ctx: ServiceContext | None = None,
    worker: RunWorkerManager | None = None,
    *,
    allowed_hosts: list[str] | None = None,
) -> FastAPI:
    """Create the Crucible FastAPI app with all API routes and UI fallback."""
    service_ctx = ctx or ServiceContext()
    run_worker = worker or RunWorkerManager()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        load_plugins(service_ctx.root_dir)
        run_worker.recover_runs(service_ctx)
        yield

    app = FastAPI(
        title="Crucible Service API",
        version=crucible_version,
        description="Reproducible, contamination-resistant LLM evaluation harness API.",
        lifespan=lifespan,
    )
    app.state.ctx = service_ctx
    app.state.worker = run_worker

    # S11: DNS rebinding guard
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=allowed_hosts or sorted(_LOOPBACK_HOSTS),
    )

    # S11: same-origin guard on mutating requests when Origin header is present
    @app.middleware("http")
    async def _origin_guard(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        if request.method in _MUTATING_METHODS:
            origin = request.headers.get("origin")
            if origin:
                origin_host = (urlparse(origin).hostname or "").lower()
                if origin_host not in _LOOPBACK_HOSTS:
                    return JSONResponse(
                        status_code=403,
                        content={"detail": f"Cross-origin request rejected: {origin_host!r}"},
                    )
        return await call_next(request)

    @app.exception_handler(ServiceError)
    async def _service_error_handler(_request: Request, exc: ServiceError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=exc.detail)

    app.include_router(routes_env.router)
    app.include_router(routes_models.router)
    app.include_router(routes_studies.router)
    app.include_router(routes_runs.router)
    app.include_router(routes_results.router)
    app.include_router(routes_analysis.router)
    app.include_router(routes_reports.router)

    # Serve built Console assets if present (WP5), otherwise placeholder HTML
    pkg_dist = Path(__file__).resolve().parent.parent / "console_dist"
    repo_dist = service_ctx.root_dir / "console" / "dist"
    static_dir = pkg_dist if pkg_dist.exists() else (repo_dist if repo_dist.exists() else None)
    if static_dir is not None:
        app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="console")
    else:

        @app.get("/", response_class=HTMLResponse, include_in_schema=False)
        def index() -> HTMLResponse:
            return HTMLResponse(_PLACEHOLDER_PATH.read_text(encoding="utf-8"))

    return app
