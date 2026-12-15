"""API REST (FastAPI) de PhishGuard.

Ejecutar desde la raíz del repositorio:
    uvicorn api.main:app --host 0.0.0.0 --port 8000
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import update

from api.config import Settings
from api.binding import router_ips
from api.database import Base, build_engine, build_session_factory, migrate
from api.ml_service import MLService
from api.models import Station
from api.routers import (auth, dashboard, devices, events, measurements, predict, stations, system, telemetry,
                         whitelist)
from api.seed import seed_database


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Primero el modelo: si el hash no coincide, la API no arranca.
        app.state.ml = MLService(settings.model_path, settings.model_card_path)
        settings.resolve_jwt_secret()
        engine = build_engine(settings.db_path)
        Base.metadata.create_all(engine)
        migrate(engine)
        app.state.router_ips = router_ips(settings.router_ips)
        if app.state.router_ips:  # IP del router guardadas antes como si fueran de una PC
            with engine.begin() as conexion:
                conexion.execute(update(Station).where(Station.ip_address.in_(app.state.router_ips))
                                 .values(ip_address=None))
        app.state.settings = settings
        app.state.session_factory = build_session_factory(engine)
        with app.state.session_factory() as db:
            seed_database(db, settings)
        yield
        engine.dispose()

    app = FastAPI(title="PhishGuard API", version="1.0.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=settings.cors_origin_regex,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type"],
    )
    for modulo in (system, auth, predict, telemetry, dashboard, stations, whitelist, events, measurements,
                   devices):
        app.include_router(modulo.router)
    return app


app = create_app()
