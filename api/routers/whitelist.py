from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.deps import current_user, get_db, require_admin
from api.models import AdminUser, WhitelistDomain
from api.schemas import WhitelistIn, WhitelistOut

router = APIRouter(prefix="/whitelist", tags=["lista blanca"],
                   dependencies=[Depends(current_user)])


def _obtener(db: Session, item_id: int) -> WhitelistDomain:
    item = db.get(WhitelistDomain, item_id)
    if item is None:
        raise HTTPException(404, "Dominio no encontrado")
    return item


def _guardar(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "El dominio ya está en la lista") from None


@router.get("", response_model=list[WhitelistOut])
def listar(db: Session = Depends(get_db)):
    return list(db.scalars(select(WhitelistDomain).order_by(WhitelistDomain.domain)))


@router.post("", response_model=WhitelistOut, status_code=201)
def crear(datos: WhitelistIn, db: Session = Depends(get_db),
          usuario: AdminUser = Depends(require_admin)):
    item = WhitelistDomain(**datos.model_dump(), added_by=usuario.username)
    db.add(item)
    _guardar(db)
    return item


@router.put("/{item_id}", response_model=WhitelistOut, dependencies=[Depends(require_admin)])
def editar(item_id: int, datos: WhitelistIn, db: Session = Depends(get_db)):
    item = _obtener(db, item_id)
    item.domain, item.description = datos.domain, datos.description
    _guardar(db)
    return item


@router.delete("/{item_id}", status_code=204, dependencies=[Depends(require_admin)])
def eliminar(item_id: int, db: Session = Depends(get_db)):
    db.delete(_obtener(db, item_id))
    db.commit()
