from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from api.binding import bind, client_ip, conflict, reverse_dns
from api.deps import get_db, get_station
from api.models import BRANCHES, HardwareMetric, NavigationEvent, Station
from api.schemas import ClaimIn, ClientTimingIn, DeviceId, HardwareIn, StationChoice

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


@router.get("/stations", response_model=list[StationChoice])
def estaciones_disponibles(device_id: DeviceId | None = None, db: Session = Depends(get_db)):
    """Lista para la configuración de la extensión: solo las activas, marcando las ocupadas."""
    estaciones = db.scalars(select(Station).where(Station.is_active).order_by(Station.pc_code)).all()
    # Por sede en el orden del panel (LYB, Piura, Grau) y, dentro de cada una, por código.
    estaciones = sorted(estaciones, key=lambda s: BRANCHES.index(s.branch) if s.branch in BRANCHES else len(BRANCHES))
    return [StationChoice(
        pc_code=s.pc_code, branch=s.branch,
        occupied=s.device_id is not None and s.device_id != device_id,
        mine=device_id is not None and s.device_id == device_id,
    ) for s in estaciones]


@router.post("/stations/{pc_code}/claim")
def reclamar_estacion(pc_code: str, datos: ClaimIn, request: Request, db: Session = Depends(get_db)):
    """La extensión reserva su código al guardar la configuración. 409 si es de otro equipo."""
    estacion = get_station(db, pc_code.strip().upper())
    if not estacion.is_active:
        raise HTTPException(409, f"La estación {estacion.pc_code} está desactivada en el panel.")
    if not bind(db, estacion, datos.device_id):
        raise conflict(estacion)
    estacion.ip_address = client_ip(request) or estacion.ip_address
    estacion.hostname = reverse_dns(estacion.ip_address) or estacion.hostname
    db.commit()
    return {"pc_code": estacion.pc_code, "branch": estacion.branch,
            "ip_address": estacion.ip_address, "hostname": estacion.hostname}


@router.get("/stations/{pc_code}")
def estacion_registrada(pc_code: str, db: Session = Depends(get_db)):
    """Permite a la extensión y al agente validar su código sin credenciales."""
    estacion = get_station(db, pc_code.strip().upper())
    return {"pc_code": estacion.pc_code, "branch": estacion.branch, "is_active": estacion.is_active}
