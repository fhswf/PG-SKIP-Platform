"""Compose the application; domain logic and HTTP endpoints live in their packages."""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
import threading

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .calculation.selection import register_routes as register_selection_routes
from .catalog.imports import register_routes as register_catalog_routes
from .config import Settings, load_settings
from .db import Database
from .documents.sources import workbook_sources
from .intelligence.workflow import register_routes as register_explanation_routes
from .processing import ProcessingService
from .web import library, offers, processes, templates as template_routes
from .web.context import AppContext


BASE_DIR = Path(__file__).parent


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    database = Database(settings.database_path)
    processing = ProcessingService(settings, database, AppContext.get_process)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        processing.initialize()
        thread = threading.Thread(target=processing.worker, name="analysis-worker", daemon=True)
        thread.start()
        try:
            yield
        finally:
            processing.stop_event.set()
            thread.join(timeout=3)

    app = FastAPI(title="SKIP Angebotsprozess", lifespan=lifespan)
    app.state.settings = settings
    app.state.database = database
    app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
    templates = Jinja2Templates(directory=BASE_DIR / "templates")
    templates.env.filters['workbook_sources'] = workbook_sources
    context = AppContext(settings, database, templates, processing)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    @app.get("/healthz")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/readyz")
    def ready() -> dict:
        with database.connect() as connection:
            connection.execute("SELECT 1").fetchone()
        return {"status": "ready"}

    for routes in (processes, library, template_routes, offers):
        routes.register_routes(app, context)
    register_catalog_routes(app, database, templates, settings, context.user)
    register_selection_routes(app, database, context.user, context.get_process, processing.refresh_exports)
    register_explanation_routes(app, database, context.user, context.get_process)
    return app


app = create_app()
