"""Candado código-equipo: cada código de estación queda vinculado a una sola extensión.

La extensión genera un identificador aleatorio al instalarse y el agente de monitoreo se identifica
con el nombre de Windows del equipo. El primer equipo que usa un código libre lo reserva; otro
equipo con el mismo código, o el mismo equipo con otro código, recibe 409 hasta que el
administrador lo libere. Así los datos de dos PC nunca se mezclan bajo un mismo código.
"""

import ipaddress
import socket
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from pathlib import Path

from fastapi import HTTPException, Request
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from api.models import Station, utcnow

_dns = ThreadPoolExecutor(max_workers=2, thread_name_prefix="dns-inverso")


def router_ips(extra: str = "", route_table: Path = Path("/proc/net/route")) -> frozenset[str]:
    """IP que no identifican a una PC: la puerta de enlace del servidor y las indicadas a mano.

    Si las PC están en otra red, el router les cambia la dirección y todas llegan con la suya;
    guardarla como "IP de la estación" daría la misma IP falsa a todas.
    """
    ips = {ip.strip() for ip in extra.split(",") if ip.strip()}
    try:
        for linea in route_table.read_text().splitlines()[1:]:
            campos = linea.split()
            if len(campos) > 2 and campos[1] == "00000000" and campos[2] != "00000000":
                ips.add(str(ipaddress.IPv4Address(int(campos[2], 16).to_bytes(4, "little"))))
    except (OSError, ValueError):
        pass  # fuera de Linux no hay tabla que leer: quedan solo las indicadas a mano
    return frozenset(ips)


def client_ip(request: Request) -> str | None:
    """IP de origen tal como la ve el servidor (el navegador no puede leer la suya).

    None si es la del router: entonces no es la IP real de la PC y no se guarda.
    """
    host = request.client.host if request.client else None
    if not host or host in getattr(request.app.state, "router_ips", frozenset()):
        return None
    return host[:45]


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


def _ocupada(estacion: Station) -> HTTPException:
    donde = f" (IP {estacion.ip_address})" if estacion.ip_address else ""
    return HTTPException(409, f"La estación {estacion.pc_code} ya está vinculada a otro equipo{donde}. "
                              "Elija otro código o pida al administrador que la libere.")


def _ya_tiene_codigo(codigo: str) -> HTTPException:
    return HTTPException(409, f"Este equipo ya está vinculado a {codigo}. Para cambiarle el código, "
                              f"el administrador debe pulsar «Liberar» en {codigo} (panel, Estaciones).")


def bind(db: Session, estacion: Station, device_id: str) -> None:
    """Vincula la estación a este equipo. 409 si es de otro equipo o si este ya tiene otro código.

    Un equipo no cambia de código por su cuenta: así una PC que ya envió datos como PC-LYB-03
    no puede empezar a enviarlos como PC-LYB-01 por un error al configurar. Solo el
    administrador, al liberar, permite el cambio.
    """
    if estacion.device_id == device_id:
        return
    otra = db.scalar(select(Station.pc_code).where(Station.device_id == device_id, Station.id != estacion.id))
    if otra:
        raise _ya_tiene_codigo(otra)
    # La condición va dentro del UPDATE: si dos equipos reclaman a la vez, solo uno gana.
    tomada = db.execute(
        update(Station)
        .where(Station.id == estacion.id, Station.device_id.is_(None))
        .values(device_id=device_id, claimed_at=utcnow())
        .execution_options(synchronize_session=False))
    db.refresh(estacion)
    if tomada.rowcount == 0:
        raise _ocupada(estacion)


def bind_agent(db: Session, estacion: Station, hostname: str) -> None:
    """Lo mismo para el agente de monitoreo, identificado por el nombre de Windows del equipo."""
    if estacion.agent_hostname and estacion.agent_hostname.casefold() != hostname.casefold():
        raise HTTPException(409, f"{estacion.pc_code} ya está registrada para el equipo "
                                 f"{estacion.agent_hostname}, y este equipo es {hostname}. Revise el código "
                                 "en iniciar_monitor.bat o pida al administrador que la libere.")
    otra = db.scalar(select(Station.pc_code).where(
        func.lower(Station.agent_hostname) == hostname.casefold(), Station.id != estacion.id))
    if otra:
        raise HTTPException(409, f"Este equipo ({hostname}) ya está registrado como {otra}. Revise el código "
                                 f"en iniciar_monitor.bat o pida al administrador que libere {otra}.")
    estacion.agent_hostname = hostname


def release(estacion: Station) -> None:
    estacion.device_id = None
    estacion.claimed_at = None
    estacion.agent_hostname = None
