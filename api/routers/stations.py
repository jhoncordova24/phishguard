from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.binding import release
from api.deps import current_user, get_db, require_admin
from api.models import Station, estacion_operativa
from api.schemas import StationIn, StationOut

router = APIRouter(prefix="/stations", tags=["estaciones"], dependencies=[Depends(current_user)])


def _obtener(db: Session, station_id: int) -> Station:
    estacion = db.get(Station, station_id)
    if estacion is None:
        raise HTTPException(404, "Estación no encontrada")
    return estacion


def _guardar(db: Session, conflicto: str) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, conflicto) from None


@router.get("", response_model=list[StationOut])
def listar(connected: bool = False, db: Session = Depends(get_db)):
    consulta = select(Station).order_by(Station.pc_code)
    if connected:
        consulta = consulta.where(estacion_operativa())
    return list(db.scalars(consulta))


@router.get("/{station_id}", response_model=StationOut)
def obtener(station_id: int, db: Session = Depends(get_db)):
    return _obtener(db, station_id)


@router.post("", response_model=StationOut, status_code=201, dependencies=[Depends(require_admin)])
def crear(datos: StationIn, db: Session = Depends(get_db)):
    estacion = Station(**datos.model_dump(), last_seen_at=None)
    db.add(estacion)
    _guardar(db, "Ya existe una estación con ese pc_code")
    return estacion


@router.put("/{station_id}", response_model=StationOut, dependencies=[Depends(require_admin)])
def editar(station_id: int, datos: StationIn, db: Session = Depends(get_db)):
    estacion = _obtener(db, station_id)
    for campo, valor in datos.model_dump().items():
        setattr(estacion, campo, valor)
    _guardar(db, "Ya existe una estación con ese pc_code")
    return estacion


@router.post("/{station_id}/release", response_model=StationOut, dependencies=[Depends(require_admin)])
def liberar(station_id: int, db: Session = Depends(get_db)):
    """Desvincula el equipo, para reasignar el código a otra PC (p. ej. tras un cambio de equipo)."""
    estacion = _obtener(db, station_id)
    release(estacion)
    db.commit()
    return estacion


@router.delete("/{station_id}", status_code=204, dependencies=[Depends(require_admin)])
def eliminar(station_id: int, db: Session = Depends(get_db)):
    db.delete(_obtener(db, station_id))
    _guardar(db, "La estación tiene registros: desactívela (is_active=false) en lugar de borrarla")
