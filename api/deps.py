"""Dependencias compartidas por los routers: sesión, autenticación y filtros."""

from collections.abc import Iterator
from datetime import date, datetime, time, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.config import LOCAL_TZ
from api.models import AdminUser, NavigationEvent, Station
from api.schemas import Action, AuditStatus, Branch
from api.security import decode_token

_bearer = HTTPBearer(auto_error=False)


def get_db(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as db:
        yield db


def current_user(
    request: Request,
    credenciales: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> AdminUser:
    error = HTTPException(401, "Token ausente o inválido", headers={"WWW-Authenticate": "Bearer"})
    if credenciales is None:
        raise error
    try:
        username = decode_token(credenciales.credentials, request.app.state.settings.jwt_secret)
    except jwt.InvalidTokenError:
        raise error from None
    usuario = db.scalar(select(AdminUser).where(AdminUser.username == username))
    if usuario is None:
        raise error
    return usuario


def require_admin(usuario: AdminUser = Depends(current_user)) -> AdminUser:
    if usuario.role != "admin_dti":
        raise HTTPException(403, "Requiere rol admin_dti")
    return usuario


def get_station(db: Session, pc_code: str) -> Station:
    estacion = db.scalar(select(Station).where(Station.pc_code == pc_code))
    if estacion is None:
        raise HTTPException(404, f"Estación no registrada: {pc_code}")
    return estacion


def _inicio_utc(dia: date) -> datetime:
    """Medianoche de Perú de ese día, expresada en UTC sin zona (como se guarda)."""
    return datetime.combine(dia, time.min, LOCAL_TZ).astimezone(timezone.utc).replace(tzinfo=None)


def date_range(date_from: date | None = None, date_to: date | None = None):
    """Rango en días de Perú, ambos extremos incluidos."""
    desde = _inicio_utc(date_from) if date_from else None
    hasta = _inicio_utc(date_to + timedelta(days=1)) if date_to else None
    return desde, hasta


def apply_range(consulta, columna, rango):
    desde, hasta = rango
    if desde is not None:
        consulta = consulta.where(columna >= desde)
    if hasta is not None:
        consulta = consulta.where(columna < hasta)
    return consulta


def event_query(
    branch: Branch | None = None,
    pc_code: str | None = None,
    action: Action | None = None,
    audit_status: AuditStatus | None = None,
    rango=Depends(date_range),
):
    consulta = select(NavigationEvent).join(NavigationEvent.station)
    if branch:
        consulta = consulta.where(Station.branch == branch)
    if pc_code:
        consulta = consulta.where(Station.pc_code == pc_code.upper())
    if action:
        consulta = consulta.where(NavigationEvent.action_taken == action)
    if audit_status:
        consulta = consulta.where(NavigationEvent.audit_status == audit_status)
    return apply_range(consulta, NavigationEvent.created_at, rango)
