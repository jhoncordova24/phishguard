from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.deps import get_db
from api.models import AdminUser
from api.schemas import LoginIn, TokenOut
from api.security import create_token, verify_password

router = APIRouter(prefix="/auth", tags=["autenticación"])


@router.post("/login", response_model=TokenOut)
def login(datos: LoginIn, request: Request, db: Session = Depends(get_db)):
    usuario = db.scalar(select(AdminUser).where(AdminUser.username == datos.username))
    if usuario is None or not verify_password(datos.password, usuario.password_hash):
        raise HTTPException(401, "Usuario o contraseña incorrectos")
    settings = request.app.state.settings
    token = create_token(usuario.username, settings.jwt_secret, settings.jwt_expire_minutes)
    return TokenOut(access_token=token, role=usuario.role, full_name=usuario.full_name)
