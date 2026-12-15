"""Equipos en vivo: qué PC está encendida, qué extensión está activa o en pausa, y pausa remota.

Señales disponibles (no hay otra forma de saberlo desde el servidor):
- Extensión: consulta /telemetry/schedule cada 2 minutos con Chrome abierto, y /predict al navegar.
- PC: el agente de medición programada avisa cada minuto (si está instalado).
Durante la basal de una medición la extensión no consulta nada a propósito: se muestra en pausa.
"""

import logging
from datetime import timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.deps import current_user, get_db, require_admin
from api.models import AdminUser, Station, utcnow
from api.routers.measurements import _iso, proxima
from api.routers.stations import _obtener

router = APIRouter(prefix="/devices", tags=["equipos"], dependencies=[Depends(current_user)])
log = logging.getLogger("phishguard.devices")

EXTENSION_VIVA = timedelta(minutes=5)   # consulta cada 2 min: 5 min sin señal ya es "sin señal"
AGENTE_VIVO = timedelta(minutes=3)      # avisa cada minuto
PAUSA_PREVIA = timedelta(minutes=2)     # la extensión se pausa 2 min antes de la basal


class PauseIn(BaseModel):
    paused: bool


def _equipo(s: Station, ahora, run) -> dict:
    vista = max((t for t in (s.schedule_seen_at, s.last_seen_at) if t), default=None)
    viva = bool(vista and ahora - vista < EXTENSION_VIVA)
    agente_vivo = bool(s.agent_seen_at and ahora - s.agent_seen_at < AGENTE_VIVO)
    en_medicion = bool(run and run.incluye(s.pc_code) and run.start_at - PAUSA_PREVIA <= ahora < run.basal_end
                       and s.schedule_seen_at and s.schedule_seen_at >= run.created_at)
    if not s.device_id:
        extension = "no_instalada"
    elif en_medicion:
        extension = "medicion"      # en pausa por la basal; no consulta hasta que termine
    elif not viva:
        extension = "sin_senal"
    elif s.remote_paused:
        extension = "pausada" if s.extension_state == "pausada" else "pausa_pendiente"
    elif s.extension_state == "pausada":
        extension = "reanudacion_pendiente"
    else:
        extension = "activa"
    return {
        "id": s.id, "pc_code": s.pc_code, "assigned_user": s.assigned_user, "area": s.area,
        "branch": s.branch, "hostname": s.hostname, "ip_address": s.ip_address,
        "pc": "encendida" if agente_vivo or viva else "sin_senal",
        "has_agent": s.agent_hostname is not None,
        "agent_seen_at": _iso(s.agent_seen_at),
        "extension": extension,
        "extension_seen_at": _iso(vista),
        "extension_version": s.extension_version,
        "remote_paused": s.remote_paused,
        "remote_paused_at": _iso(s.remote_paused_at),
        "remote_paused_by": s.remote_paused_by,
    }


@router.get("")
def listar(db: Session = Depends(get_db)):
    ahora = utcnow()
    run = proxima(db)
    estaciones = db.scalars(select(Station).where(Station.is_active).order_by(Station.pc_code))
    return [_equipo(s, ahora, run) for s in estaciones]


@router.post("/{station_id}/pause")
def pausar(station_id: int, datos: PauseIn, usuario: AdminUser = Depends(require_admin),
           db: Session = Depends(get_db)):
    """Pausa o reanuda la extensión de una PC. Llega a la PC en su siguiente consulta (máx. 2 min)."""
    estacion = _obtener(db, station_id)
    if estacion.remote_paused != datos.paused:
        estacion.remote_paused = datos.paused
        estacion.remote_paused_at = utcnow()
        estacion.remote_paused_by = usuario.username
        db.commit()
        log.warning("%s %s la extensión de %s", usuario.username,
                    "pausó" if datos.paused else "reanudó", estacion.pc_code)
    return _equipo(estacion, utcnow(), proxima(db))
