from __future__ import annotations
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.database import SessionLocal, init_db
from app.middleware.logging_middleware import RequestTimingMiddleware
from app.routers import admin_models, assets, auth, images_ai, inspections, maintenance, map_history, reports_notifications
from app.services.seed import seed_database

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.ensure_dirs()
    init_db()
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="AI-Powered Crack & Damage Assessment Platform for Civil Infrastructure",
    lifespan=lifespan,
)

app.add_middleware(RequestTimingMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(assets.router)
app.include_router(inspections.router)
app.include_router(images_ai.router)
app.include_router(map_history.router)
app.include_router(maintenance.router)
app.include_router(reports_notifications.router)
app.include_router(admin_models.router)


@app.get("/health", tags=["Health"])
def health_root():
    return {"status": "ok", "service": settings.APP_NAME, "version": settings.APP_VERSION}
