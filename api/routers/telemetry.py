from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from api.binding import bind, bind_agent, client_ip, reverse_dns
from api.deps import get_db, get_station
from api.models import BRANCHES, HardwareMetric, NavigationEvent, Station, utcnow
from api.routers.measurements import proxima, salida
from api.schemas import AgentIn, ClaimIn, ClientTimingIn, DeviceId, HardwareIn, ScheduleOut, StationChoice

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
    # Prueba con algunas PC: las demás no participan y sus agentes no deben sumar muestras.
    run = proxima(db)
    if run and run.station_codes and run.start_at <= utcnow() < run.end_at:
        lote = [m for m in lote if run.incluye(m.pc_code.upper() if m.pc_code else None)]
        if not lote:
            return {"inserted": 0} if isinstance(datos, list) else {"id": None}
    muestras = [HardwareMetric(station_id=estaciones.get(m.pc_code),
                               **m.model_dump(exclude={"pc_code"}, exclude_none=True))
                for m in lote]
    db.add_all(muestras)
    db.commit()
    return {"inserted": len(muestras)} if isinstance(datos, list) else {"id": muestras[0].id}


@router.get("/schedule", response_model=ScheduleOut)
def programacion(request: Request, device_id: DeviceId | None = None,
                 version: Annotated[str | None, Query(max_length=16, pattern=r"^[0-9.]+$")] = None,
                 agent: Literal["server"] | None = None,
                 state: Literal["activa", "pausada"] | None = None, db: Session = Depends(get_db)):
    """Próxima medición programada, para la extensión (pausa) y los agentes (fases).

    Incluye la hora del servidor: cada equipo corrige así la diferencia con su propio reloj.
    """
    ahora = utcnow()
    estacion = None
    if device_id:  # el panel muestra la última señal de cada extensión, su versión y su estado
        estacion = db.scalar(select(Station).where(Station.device_id == device_id))
        if estacion:
            estacion.schedule_seen_at = ahora
            estacion.extension_version = version or estacion.extension_version
            estacion.extension_state = state or estacion.extension_state
            db.commit()
    if agent == "server":
        request.app.state.server_agent_seen_at = ahora
    run = proxima(db)
    if run and estacion and not run.incluye(estacion.pc_code):
        run = None  # prueba con otras PC: esta extensión no se pausa
    return ScheduleOut(server_time=ahora, run=salida(run) if run else None,
                       paused=bool(estacion and estacion.remote_paused))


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
        has_history=s.last_seen_at is not None,
    ) for s in estaciones]


@router.post("/stations/{pc_code}/claim")
def reclamar_estacion(pc_code: str, datos: ClaimIn, request: Request, db: Session = Depends(get_db)):
    """La extensión reserva su código al guardar la configuración. 409 si es de otro equipo."""
    estacion = get_station(db, pc_code.strip().upper())
    _activa(estacion)
    bind(db, estacion, datos.device_id)
    ip = client_ip(request)
    if ip:
        estacion.ip_address = ip
        if not estacion.agent_hostname:  # el nombre que da el agente es más fiable que el DNS
            estacion.hostname = reverse_dns(ip) or estacion.hostname
    db.commit()
    return {"pc_code": estacion.pc_code, "branch": estacion.branch,
            "ip_address": estacion.ip_address, "hostname": estacion.hostname}


@router.post("/stations/{pc_code}/agent")
def registrar_agente(pc_code: str, datos: AgentIn, request: Request, db: Session = Depends(get_db)):
    """El agente de monitoreo se presenta al arrancar con el nombre e IP reales de la PC.

    409 si ese código ya es de otro equipo o si este equipo ya usa otro código: el agente se
    detiene antes de medir y nada se registra con un código equivocado.
    """
    estacion = get_station(db, pc_code.strip().upper())
    _activa(estacion)
    bind_agent(db, estacion, datos.hostname)
    estacion.hostname = datos.hostname
    estacion.agent_seen_at = utcnow()
    ip_local = datos.ip_address if datos.ip_address and not datos.ip_address.is_loopback else None
    estacion.ip_address = str(ip_local) if ip_local else client_ip(request) or estacion.ip_address
    db.commit()
    return {"pc_code": estacion.pc_code, "branch": estacion.branch,
            "ip_address": estacion.ip_address, "hostname": estacion.hostname}


def _activa(estacion: Station) -> None:
    if not estacion.is_active:
        raise HTTPException(409, f"La estación {estacion.pc_code} está desactivada en el panel.")


@router.get("/stations/{pc_code}")
def estacion_registrada(pc_code: str, db: Session = Depends(get_db)):
    """Permite a la extensión y al agente validar su código sin credenciales."""
    estacion = get_station(db, pc_code.strip().upper())
    return {"pc_code": estacion.pc_code, "branch": estacion.branch, "is_active": estacion.is_active}
