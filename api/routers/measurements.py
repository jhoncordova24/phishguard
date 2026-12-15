"""Mediciones programadas (OE2): basal y operación sin tocar cada PC.

A la hora programada las extensiones se pausan solas (no interceptan ni se ejecutan) durante la
basal y se reanudan para la operación. Los agentes de monitoreo siguen las mismas horas.
"""

import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from api.deps import current_user, get_db, require_admin
from api.models import HardwareMetric, MeasurementRun, NavigationEvent, Station, estacion_operativa, utcnow
from api.schemas import MeasurementIn, MeasurementOut

router = APIRouter(prefix="/measurements", tags=["mediciones"], dependencies=[Depends(current_user)])

# Un agente avisa cada minuto; si lleva más de 5 sin avisar, no está listo.
AGENTE_ACTIVO = timedelta(minutes=5)
log = logging.getLogger("phishguard.measurements")
MAX_ANTICIPACION = timedelta(days=30)


def salida(run: MeasurementRun) -> MeasurementOut:
    out = MeasurementOut.model_validate(run)
    out.status = run.estado(utcnow())
    return out


def proxima(db: Session) -> MeasurementRun | None:
    """La medición en curso o la siguiente (no cancelada y sin terminar)."""
    ahora = utcnow()
    for run in db.scalars(select(MeasurementRun).where(MeasurementRun.cancelled_at.is_(None))
                          .order_by(MeasurementRun.start_at)):
        if run.end_at > ahora:
            return run
    return None


def _iso(valor: datetime | None) -> str | None:
    return valor.replace(tzinfo=timezone.utc).isoformat() if valor else None


def _obtener(db: Session, run_id: int) -> MeasurementRun:
    run = db.get(MeasurementRun, run_id)
    if run is None:
        raise HTTPException(404, "Medición no encontrada")
    return run


@router.get("", response_model=list[MeasurementOut])
def listar(db: Session = Depends(get_db)):
    runs = db.scalars(select(MeasurementRun).order_by(MeasurementRun.start_at.desc()).limit(20))
    return [salida(r) for r in runs]


@router.post("", response_model=MeasurementOut, status_code=201)
def programar(datos: MeasurementIn, request: Request, db: Session = Depends(get_db),
              usuario=Depends(require_admin)):
    ahora = utcnow()
    anticipacion = timedelta(minutes=request.app.state.settings.measurement_lead_minutes)
    if datos.start_at < ahora + anticipacion:
        raise HTTPException(422, f"Programe con al menos {anticipacion.seconds // 60} minutos de anticipación, "
                                 "para que todas las extensiones reciban la programación.")
    if datos.start_at > ahora + MAX_ANTICIPACION:
        raise HTTPException(422, "Programe dentro de los próximos 30 días.")
    codigos = None
    if datos.stations:
        pedidas = {c.upper() for c in datos.stations}
        existen = set(db.scalars(select(Station.pc_code).where(Station.pc_code.in_(pedidas), Station.is_active)))
        if faltan := sorted(pedidas - existen):
            raise HTTPException(422, f"Estaciones no registradas o desactivadas: {', '.join(faltan)}")
        codigos = ",".join(sorted(pedidas))
    nueva = MeasurementRun(start_at=datos.start_at, basal_minutes=datos.basal_minutes,
                           operacion_minutes=datos.operacion_minutes, created_by=usuario.username,
                           station_codes=codigos)
    # Dos mediciones superpuestas mezclarían sus fases.
    for otra in db.scalars(select(MeasurementRun).where(MeasurementRun.cancelled_at.is_(None))):
        if otra.end_at > ahora and otra.start_at < nueva.end_at and nueva.start_at < otra.end_at:
            raise HTTPException(409, f"Se cruza con la medición #{otra.id}. Cancélela o elija otra hora.")
    db.add(nueva)
    db.commit()
    return salida(nueva)


@router.post("/{run_id}/cancel", response_model=MeasurementOut, dependencies=[Depends(require_admin)])
def cancelar(run_id: int, db: Session = Depends(get_db)):
    run = _obtener(db, run_id)
    if run.estado(utcnow()) in ("terminada", "cancelada"):
        raise HTTPException(409, "La medición ya terminó o ya estaba cancelada.")
    run.cancelled_at = utcnow()
    db.commit()
    return salida(run)


@router.delete("/{run_id}")
def eliminar(run_id: int, db: Session = Depends(get_db), usuario=Depends(require_admin)):
    """Borra una medición de prueba y todas las muestras de CPU y RAM tomadas en su horario.

    Se usa para que una prueba no se mezcle con la medición real. No toca eventos ni latencias.
    """
    run = _obtener(db, run_id)
    if run.estado(utcnow()) in ("programada", "basal", "operacion"):
        raise HTTPException(409, "La medición sigue activa: cancélela primero.")
    borradas = db.execute(delete(HardwareMetric).where(
        HardwareMetric.recorded_at >= run.start_at, HardwareMetric.recorded_at < run.end_at)).rowcount
    db.delete(run)
    db.commit()
    log.warning("%s eliminó la medición #%s y %s muestras", usuario.username, run_id, borradas)
    return {"deleted_samples": borradas}


@router.get("/{run_id}/status")
def estado(run_id: int, request: Request, db: Session = Depends(get_db)):
    """Preparación y avance por estación: lo que el administrador revisa sin ir a cada PC."""
    run = _obtener(db, run_id)
    ahora = utcnow()
    muestras = dict(((sid, fase), n) for sid, fase, n in db.execute(
        select(HardwareMetric.station_id, HardwareMetric.phase, func.count())
        .where(HardwareMetric.recorded_at >= run.start_at, HardwareMetric.recorded_at < run.end_at)
        .group_by(HardwareMetric.station_id, HardwareMetric.phase)))
    # Una página analizada durante la basal significa que PhishGuard no estaba en pausa.
    en_basal = dict(db.execute(
        select(NavigationEvent.station_id, func.count())
        .where(NavigationEvent.created_at >= run.start_at, NavigationEvent.created_at < run.basal_end)
        .group_by(NavigationEvent.station_id)).all())
    estaciones = [s for s in db.scalars(select(Station).where(Station.is_active, estacion_operativa())
                                        .order_by(Station.pc_code)) if run.incluye(s.pc_code)]
    visto_servidor = getattr(request.app.state, "server_agent_seen_at", None)
    return {
        "run": salida(run),
        "server": {
            "agent_ready": bool(visto_servidor and ahora - visto_servidor < AGENTE_ACTIVO),
            "agent_seen_at": _iso(visto_servidor),
            "basal_samples": muestras.get((None, "basal"), 0),
            "operacion_samples": muestras.get((None, "operacion"), 0),
        },
        "stations": [{
            "pc_code": s.pc_code, "branch": s.branch, "hostname": s.hostname,
            "extension_version": s.extension_version,
            "schedule_received": bool(s.schedule_seen_at and s.schedule_seen_at >= run.created_at),
            "agent_ready": bool(s.agent_seen_at and ahora - s.agent_seen_at < AGENTE_ACTIVO),
            "agent_seen_at": _iso(s.agent_seen_at),
            "basal_samples": muestras.get((s.id, "basal"), 0),
            "operacion_samples": muestras.get((s.id, "operacion"), 0),
            "events_in_basal": en_basal.get(s.id, 0),
        } for s in estaciones],
    }
