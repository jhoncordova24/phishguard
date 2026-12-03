from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import update
from sqlalchemy.orm import Session

from api.deps import get_db, get_station
from api.models import HardwareMetric, NavigationEvent
from api.schemas import ClientTimingIn, HardwareIn

router = APIRouter(prefix="/telemetry", tags=["telemetría"])


@router.patch("/events/{event_id}/client-timing")
def client_timing(event_id: int, datos: ClientTimingIn, db: Session = Depends(get_db)):
    """Se acepta una sola vez por evento, para que una medición no se pueda sobrescribir."""
    resultado = db.execute(
        update(NavigationEvent)
        .where(NavigationEvent.id == event_id, NavigationEvent.t_total_ms.is_(None))
        .values(**datos.model_dump()))
    if resultado.rowcount == 0:
        if db.get(NavigationEvent, event_id) is None:
            raise HTTPException(404, "Evento no encontrado")
        raise HTTPException(409, "Los tiempos de este evento ya fueron registrados")
    db.commit()
    return {"event_id": event_id, **datos.model_dump()}


@router.post("/hardware", status_code=201)
def hardware(datos: HardwareIn | Annotated[list[HardwareIn], Field(min_length=1, max_length=600)],
             db: Session = Depends(get_db)):
    """Acepta una muestra o un lote. El lote es atómico: se guarda completo o nada."""
    lote = datos if isinstance(datos, list) else [datos]
    estaciones = {c: get_station(db, c).id for c in {m.pc_code for m in lote if m.pc_code}}
    muestras = [HardwareMetric(station_id=estaciones.get(m.pc_code),
                               **m.model_dump(exclude={"pc_code"}, exclude_none=True))
                for m in lote]
    db.add_all(muestras)
    db.commit()
    return {"inserted": len(muestras)} if isinstance(datos, list) else {"id": muestras[0].id}


@router.get("/stations/{pc_code}")
def estacion_registrada(pc_code: str, db: Session = Depends(get_db)):
    """Permite a la extensión y al agente validar su código sin credenciales."""
    estacion = get_station(db, pc_code.strip().upper())
    return {"pc_code": estacion.pc_code, "branch": estacion.branch, "is_active": estacion.is_active}
