"""Esquemas de entrada y salida (Pydantic)."""

import re
from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import (AwareDatetime, BaseModel, ConfigDict, Field, IPvAnyAddress, PlainSerializer,
                      StringConstraints, field_validator, model_validator)

Branch = Literal["Oficinas LYB", "Tienda Piura", "Tienda Grau"]
Action = Literal["allowed", "blocked", "whitelisted"]
AuditStatus = Literal["pending", "verified_ok", "confirmed_fn", "confirmed_fp"]
Millis = Annotated[float, Field(ge=0, le=600_000, allow_inf_nan=False)]
PcCode = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True,
                                          pattern=r"^[A-Za-z0-9_\-]{1,32}$")]
# Lo genera la extensión al instalarse (crypto.randomUUID) y lo guarda en el equipo.
DeviceId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9\-]{16,64}$")]
# Las fechas se guardan en UTC; al responder se marca la zona explícitamente.
UtcDatetime = Annotated[datetime, PlainSerializer(
    lambda d: d.replace(tzinfo=timezone.utc).isoformat(), return_type=str)]

# Sufijos donde cualquiera puede registrar o publicar: nunca van en la lista blanca.
SUFIJOS_PROHIBIDOS = {
    "com.pe", "gob.pe", "org.pe", "net.pe", "edu.pe", "co.uk", "com.br", "com.ar", "com.mx",
    "github.io", "githubusercontent.com", "firebaseapp.com", "web.app", "appspot.com",
    "pages.dev", "workers.dev", "netlify.app", "vercel.app", "herokuapp.com",
    "blogspot.com", "wordpress.com", "weebly.com", "wixsite.com", "bit.ly", "tinyurl.com",
}
_RE_DOMINIO = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9\-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


class LoginIn(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=72)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    full_name: str


class PredictIn(BaseModel):
    url: str = Field(min_length=1, max_length=8192)
    pc_code: PcCode
    # Opcional para no romper extensiones antiguas; con él se aplica el candado código-equipo.
    device_id: DeviceId | None = None
    ip_address: str | None = Field(default=None, max_length=45)
    t_ext_ms: Millis | None = None


class PredictOut(BaseModel):
    event_id: int
    prediction: int
    probability: float | None
    action: Action
    t_inf_ms: float | None
    t_ext_ms: float | None


class ClientTimingIn(BaseModel):
    t_com_ms: Millis
    t_act_ms: Millis
    t_total_ms: Millis


class HardwareIn(BaseModel):
    source_type: Literal["endpoint", "server"]
    phase: Literal["basal", "operacion"]
    pc_code: PcCode | None = None
    cpu_pct: float = Field(ge=0, le=100, allow_inf_nan=False)
    ram_mb: float = Field(ge=0, allow_inf_nan=False)
    # Hora de la muestra (con zona). Necesaria al enviar en lotes; si falta, la pone el servidor.
    recorded_at: AwareDatetime | None = None

    @field_validator("recorded_at")
    @classmethod
    def _a_utc(cls, valor: datetime | None) -> datetime | None:
        return valor.astimezone(timezone.utc).replace(tzinfo=None) if valor else None

    @model_validator(mode="after")
    def _origen(self):
        if self.source_type == "endpoint" and not self.pc_code:
            raise ValueError("pc_code es obligatorio cuando source_type='endpoint'")
        if self.source_type == "server" and self.pc_code:
            raise ValueError("las muestras del servidor no llevan pc_code")
        return self


class StationIn(BaseModel):
    pc_code: PcCode
    assigned_user: str = Field(default="Sin asignar", max_length=128)
    branch: Branch
    area: str = Field(default="Por definir", max_length=64)
    ip_address: str | None = Field(default=None, max_length=45)
    hostname: str | None = Field(default=None, max_length=128)
    is_active: bool = True


class StationOut(StationIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    last_seen_at: UtcDatetime | None
    device_linked: bool = False  # el identificador del equipo no se expone, solo si existe
    claimed_at: UtcDatetime | None = None
    agent_linked: bool = False   # el agente de monitoreo de un equipo ya usa este código


class ClaimIn(BaseModel):
    device_id: DeviceId


class StationChoice(BaseModel):
    """Lo que ve la extensión al elegir su código: sin IP, trabajador ni identificadores."""
    pc_code: str
    branch: str
    occupied: bool  # vinculada a OTRO equipo
    mine: bool      # vinculada a este equipo
    has_history: bool = False  # ya envió datos: elegirla por error mezclaría dos PCs


class MeasurementIn(BaseModel):
    start_at: AwareDatetime
    basal_minutes: int = Field(30, ge=1, le=60)
    operacion_minutes: int = Field(60, ge=1, le=180)
    # Solo estas PC (para una prueba); sin lista, participan todas.
    stations: list[Annotated[str, Field(pattern=r"^[A-Za-z0-9_\-]{1,32}$")]] | None = \
        Field(None, min_length=1, max_length=100)

    @field_validator("start_at")
    @classmethod
    def _a_utc(cls, valor: datetime) -> datetime:
        return valor.astimezone(timezone.utc).replace(tzinfo=None, microsecond=0)


class MeasurementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    start_at: UtcDatetime
    basal_end: UtcDatetime
    end_at: UtcDatetime
    basal_minutes: int
    operacion_minutes: int
    created_by: str
    created_at: UtcDatetime
    cancelled_at: UtcDatetime | None
    stations: list[str] | None = None
    status: str = ""


class ScheduleOut(BaseModel):
    """Lo que leen la extensión y el agente: la hora del servidor y la próxima medición."""
    server_time: UtcDatetime
    run: MeasurementOut | None
    # Pausa ordenada desde el panel para esta extensión (solo si envió su device_id).
    paused: bool = False


class AgentIn(BaseModel):
    """El agente de monitoreo se presenta: nombre de Windows e IP local del equipo."""
    hostname: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._\-]+$")
    ip_address: IPvAnyAddress | None = None


class WhitelistIn(BaseModel):
    domain: str
    description: str = Field(default="", max_length=256)

    @field_validator("domain")
    @classmethod
    def _dominio(cls, valor: str) -> str:
        valor = valor.strip().lower().rstrip(".")
        if not _RE_DOMINIO.match(valor):
            raise ValueError("escriba solo el dominio, sin esquema, puerto ni ruta (ej. sunat.gob.pe)")
        if valor in SUFIJOS_PROHIBIDOS:
            raise ValueError("ese sufijo permite que terceros publiquen: no se puede autorizar")
        return valor


class WhitelistOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    domain: str
    description: str
    added_by: str
    created_at: UtcDatetime


class AuditIn(BaseModel):
    audit_status: AuditStatus
    audit_source: str | None = Field(default=None, max_length=256)


class EventOut(BaseModel):
    id: int
    pc_code: str
    assigned_user: str
    branch: str
    url: str
    domain: str
    prediction: int
    probability: float | None
    action_taken: str
    model_version: str
    t_ext_ms: float | None
    t_com_ms: float | None
    t_inf_ms: float | None
    t_act_ms: float | None
    t_total_ms: float | None
    audit_status: str
    audit_source: str | None
    created_at: UtcDatetime

    @classmethod
    def from_event(cls, e) -> "EventOut":
        propios = {c.name: getattr(e, c.name) for c in e.__table__.columns if c.name != "station_id"}
        return cls(pc_code=e.station.pc_code, assigned_user=e.station.assigned_user,
                   branch=e.station.branch, **propios)


class EventPage(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[EventOut]
