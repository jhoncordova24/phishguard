"""Motor SQLite (modo WAL, claves foráneas) y sesiones de SQLAlchemy."""

from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker


class Base(DeclarativeBase):
    pass


def build_engine(db_path: Path) -> Engine:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 15},
    )

    @event.listens_for(engine, "connect")
    def _pragmas(conexion, _registro):
        cursor = conexion.cursor()
        cursor.execute("PRAGMA busy_timeout=15000")  # espera si otra estación está escribiendo
        cursor.execute("PRAGMA journal_mode=WAL")    # lectores y escritor no se bloquean
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()

    return engine


def build_session_factory(engine: Engine) -> sessionmaker:
    return sessionmaker(bind=engine, expire_on_commit=False)


# Columnas agregadas después de la primera versión. create_all no altera tablas existentes,
# así que una base ya desplegada las recibe aquí, sin perder datos.
_COLUMNAS_NUEVAS = {
    "stations": {"device_id": "VARCHAR(64)", "claimed_at": "DATETIME", "agent_hostname": "VARCHAR(128)",
                 "agent_seen_at": "DATETIME", "schedule_seen_at": "DATETIME",
                 "extension_version": "VARCHAR(16)", "extension_state": "VARCHAR(16)",
                 "remote_paused": "BOOLEAN NOT NULL DEFAULT 0", "remote_paused_at": "DATETIME",
                 "remote_paused_by": "VARCHAR(64)"},
    "navigation_events": {"device_id": "VARCHAR(64)"},
    "measurement_runs": {"station_codes": "TEXT"},
}


def migrate(engine: Engine) -> None:
    with engine.begin() as conexion:
        for tabla, columnas in _COLUMNAS_NUEVAS.items():
            existentes = {fila[1] for fila in conexion.exec_driver_sql(f"PRAGMA table_info({tabla})")}
            for nombre, tipo in columnas.items():
                if nombre not in existentes:
                    conexion.exec_driver_sql(f"ALTER TABLE {tabla} ADD COLUMN {nombre} {tipo}")
        conexion.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_navigation_events_device_id ON navigation_events (device_id)")
