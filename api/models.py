"""Tablas de la base de datos. Las fechas se guardan en UTC (sin zona horaria)."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import Boolean, CheckConstraint, Float, ForeignKey, Integer, String, Text, exists, or_
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.database import Base

ROLES = ("admin_dti", "auditor")
BRANCHES = ("Oficinas LYB", "Tienda Piura", "Tienda Grau")
ACTIONS = ("allowed", "blocked", "whitelisted")
AUDIT_STATUSES = ("pending", "verified_ok", "confirmed_fn", "confirmed_fp")
SOURCE_TYPES = ("endpoint", "server")
PHASES = ("basal", "operacion")


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _en(columna: str, valores: tuple) -> CheckConstraint:
    lista = ", ".join(f"'{v}'" for v in valores)
    return CheckConstraint(f"{columna} IN ({lista})", name=f"ck_{columna}")


class AdminUser(Base):
    __tablename__ = "admin_users"
    __table_args__ = (_en("role", ROLES),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    full_name: Mapped[str] = mapped_column(String(128))
    password_hash: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Station(Base):
    __tablename__ = "stations"
    __table_args__ = (_en("branch", BRANCHES),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pc_code: Mapped[str] = mapped_column(String(32), unique=True)
    assigned_user: Mapped[str] = mapped_column(String(128), default="Sin asignar")
    branch: Mapped[str] = mapped_column(String(32), index=True)
    area: Mapped[str] = mapped_column(String(64), default="Por definir")
    ip_address: Mapped[str | None] = mapped_column(String(45))
    hostname: Mapped[str | None] = mapped_column(String(128))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_seen_at: Mapped[datetime | None]
    # Identificador aleatorio de la extensión que tiene este código: un código, un equipo.
    device_id: Mapped[str | None] = mapped_column(String(64))
    claimed_at: Mapped[datetime | None]
    # Nombre de Windows del equipo que corre el agente de monitoreo con este código.
    agent_hostname: Mapped[str | None] = mapped_column(String(128))
    agent_seen_at: Mapped[datetime | None]       # último aviso del agente (está listo para medir)
    schedule_seen_at: Mapped[datetime | None]    # última vez que la extensión leyó la programación
    extension_version: Mapped[str | None] = mapped_column(String(16))
    # Estado que la propia extensión informó en su última consulta: "activa" o "pausada".
    extension_state: Mapped[str | None] = mapped_column(String(16))
    # Pausa ordenada por el administrador desde el panel (página Equipos), con quién y cuándo.
    remote_paused: Mapped[bool] = mapped_column(Boolean, default=False)
    remote_paused_at: Mapped[datetime | None]
    remote_paused_by: Mapped[str | None] = mapped_column(String(64))

    @property
    def device_linked(self) -> bool:
        return self.device_id is not None

    @property
    def agent_linked(self) -> bool:
        return self.agent_hostname is not None


class WhitelistDomain(Base):
    __tablename__ = "whitelist_domains"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    domain: Mapped[str] = mapped_column(String(253), unique=True)
    description: Mapped[str] = mapped_column(String(256), default="")
    added_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class NavigationEvent(Base):
    __tablename__ = "navigation_events"
    __table_args__ = (
        _en("action_taken", ACTIONS),
        _en("audit_status", AUDIT_STATUSES),
        CheckConstraint("prediction IN (0, 1)", name="ck_prediction"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    station_id: Mapped[int] = mapped_column(
        ForeignKey("stations.id", ondelete="RESTRICT"), index=True)
    url: Mapped[str] = mapped_column(String)
    domain: Mapped[str] = mapped_column(String(253), index=True)
    prediction: Mapped[int] = mapped_column(Integer)
    probability: Mapped[float | None] = mapped_column(Float)  # NULL si decidió la lista blanca
    action_taken: Mapped[str] = mapped_column(String(16), index=True)
    model_version: Mapped[str] = mapped_column(String(64))
    t_ext_ms: Mapped[float | None] = mapped_column(Float)
    t_com_ms: Mapped[float | None] = mapped_column(Float)
    t_inf_ms: Mapped[float | None] = mapped_column(Float)  # NULL si no se ejecutó el modelo
    t_act_ms: Mapped[float | None] = mapped_column(Float)
    t_total_ms: Mapped[float | None] = mapped_column(Float)
    audit_status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    audit_source: Mapped[str | None] = mapped_column(String(256))
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    # Qué extensión envió el evento: permite separar los datos si un código se asignó mal.
    device_id: Mapped[str | None] = mapped_column(String(64), index=True)

    station: Mapped[Station] = relationship(lazy="joined")


class MeasurementRun(Base):
    """Medición programada desde el panel: las extensiones se pausan solas durante la basal."""
    __tablename__ = "measurement_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    start_at: Mapped[datetime] = mapped_column(index=True)  # inicio de la basal (UTC)
    basal_minutes: Mapped[int] = mapped_column(Integer)
    operacion_minutes: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    cancelled_at: Mapped[datetime | None]
    # Códigos de PC separados por comas, solo para una prueba con algunas PC; None = todas.
    station_codes: Mapped[str | None] = mapped_column(Text)

    @property
    def stations(self) -> list[str] | None:
        return self.station_codes.split(",") if self.station_codes else None

    def incluye(self, pc_code: str | None) -> bool:
        """Si la PC participa. El servidor (sin código) siempre mide."""
        return pc_code is None or self.station_codes is None or pc_code in self.stations

    @property
    def basal_end(self) -> datetime:
        return self.start_at + timedelta(minutes=self.basal_minutes)

    @property
    def end_at(self) -> datetime:
        return self.basal_end + timedelta(minutes=self.operacion_minutes)

    def estado(self, ahora: datetime) -> str:
        if self.cancelled_at:
            return "cancelada"
        if ahora < self.start_at:
            return "programada"
        if ahora < self.basal_end:
            return "basal"
        return "operacion" if ahora < self.end_at else "terminada"


class HardwareMetric(Base):
    __tablename__ = "hardware_metrics"
    __table_args__ = (_en("source_type", SOURCE_TYPES), _en("phase", PHASES))

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    station_id: Mapped[int | None] = mapped_column(
        ForeignKey("stations.id", ondelete="RESTRICT"), index=True)  # NULL = servidor
    source_type: Mapped[str] = mapped_column(String(16))
    phase: Mapped[str] = mapped_column(String(16))
    cpu_pct: Mapped[float] = mapped_column(Float)
    ram_mb: Mapped[float] = mapped_column(Float)
    recorded_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)


def estacion_operativa():
    """Filtro SQL: la estación dio señales alguna vez (extensión vinculada, conexión, eventos o muestras)."""
    return or_(
        Station.device_id.is_not(None),
        Station.last_seen_at.is_not(None),
        exists().where(NavigationEvent.station_id == Station.id),
        exists().where(HardwareMetric.station_id == Station.id),
    )
