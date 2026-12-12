from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.admin import router as admin_router
from app.api.approvals import router as approvals_router
from app.api.auth import router as auth_router
from app.api.conversations import router as conversations_router
from app.api.dashboard import router as dashboard_router
from app.api.issues import router as issues_router
from app.api.knowledge import router as knowledge_router
from app.api.prds import router as prds_router
from app.api.scenarios import router as scenarios_router
from app.core.config import settings
from app.core.database import Base, SessionLocal, engine
from app.db_seed import seed_initial_data
from app.llm.providers import LLMRouter

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("resolveops")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_initial_data(db)
    finally:
        db.close()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        version="0.1.0",
        description="Autonomous AI Product & Engineering Agent Platform",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get(f"{settings.API_PREFIX}/health", tags=["Health"])
    def health_check() -> dict[str, str | bool]:
        status_info = LLMRouter().get_provider_status()
        return {
            "status": "ok",
            "environment": settings.APP_ENV,
            "llm_provider": str(status_info["provider"]),
            "llm_model": str(status_info["model"]),
            "live_llm_ready": bool(status_info["live_llm_ready"]),
        }

    app.include_router(auth_router, prefix=settings.API_PREFIX)
    app.include_router(dashboard_router, prefix=settings.API_PREFIX)
    app.include_router(conversations_router, prefix=settings.API_PREFIX)
    app.include_router(issues_router, prefix=settings.API_PREFIX)
    app.include_router(prds_router, prefix=settings.API_PREFIX)
    app.include_router(approvals_router, prefix=settings.API_PREFIX)
    app.include_router(knowledge_router, prefix=settings.API_PREFIX)
    app.include_router(scenarios_router, prefix=settings.API_PREFIX)
    app.include_router(admin_router, prefix=settings.API_PREFIX)
    return app


app = create_app()
