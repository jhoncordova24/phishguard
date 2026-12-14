"""Candado código-equipo: cada código de estación queda vinculado a una sola extensión.

La extensión genera un identificador aleatorio al instalarse. El primer equipo que usa un código
libre lo reserva; otro equipo con el mismo código recibe 409 hasta que el administrador lo libere.
"""

import ipaddress
import socket
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout

from fastapi import HTTPException, Request
from sqlalchemy import update
from sqlalchemy.orm import Session

from api.models import Station, utcnow

_dns = ThreadPoolExecutor(max_workers=2, thread_name_prefix="dns-inverso")


def client_ip(request: Request) -> str | None:
    """IP de origen tal como la ve el servidor (el navegador no puede leer la suya)."""
    host = request.client.host if request.client else None
    return host[:45] if host else None


def reverse_dns(ip: str | None, timeout: float = 1.0) -> str | None:
    """Nombre del equipo según el DNS interno. None si no hay registro o si tarda demasiado."""
    try:
        direccion = ipaddress.ip_address(ip or "")
    except ValueError:
        return None
    if direccion.is_loopback:
        return None
    try:
        nombre = _dns.submit(socket.gethostbyaddr, str(direccion)).result(timeout=timeout)[0]
    except (OSError, FutureTimeout):
        return None
    return nombre[:128] or None


def conflict(estacion: Station) -> HTTPException:
    donde = f" (IP {estacion.ip_address})" if estacion.ip_address else ""
    return HTTPException(409, f"La estación {estacion.pc_code} ya está vinculada a otro equipo{donde}. "
                              "Elija otro código o pida al administrador que la libere.")


def bind(db: Session, estacion: Station, device_id: str) -> bool:
    """Vincula la estación a este equipo si está libre. False si pertenece a otro equipo.

    Un equipo tiene un solo código: al tomar uno nuevo, se liberan los que tuviera antes.
    La condición va dentro del UPDATE, así dos equipos que reclaman a la vez no ganan ambos.
    """
    if estacion.device_id == device_id:
        return True
    tomada = db.execute(
        update(Station)
        .where(Station.id == estacion.id, Station.device_id.is_(None))
        .values(device_id=device_id, claimed_at=utcnow())
        .execution_options(synchronize_session=False))
    if tomada.rowcount == 0:
        db.refresh(estacion)
        return False
    db.execute(
        update(Station)
        .where(Station.id != estacion.id, Station.device_id == device_id)
        .values(device_id=None, claimed_at=None)
        .execution_options(synchronize_session=False))
    db.refresh(estacion)
    return True


def release(estacion: Station) -> None:
    estacion.device_id = None
    estacion.claimed_at = None
