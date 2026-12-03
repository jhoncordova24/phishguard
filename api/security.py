"""Contraseñas (bcrypt) y tokens JWT."""

from datetime import datetime, timedelta, timezone

import jwt
from passlib.context import CryptContext

ALGORITHM = "HS256"
_pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return _pwd.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return _pwd.verify(password, password_hash)


def create_token(username: str, secret: str, expire_minutes: int) -> str:
    expira = datetime.now(timezone.utc) + timedelta(minutes=expire_minutes)
    return jwt.encode({"sub": username, "exp": expira}, secret, algorithm=ALGORITHM)


def decode_token(token: str, secret: str) -> str:
    """Devuelve el usuario del token; lanza jwt.InvalidTokenError si no es válido."""
    datos = jwt.decode(token, secret, algorithms=[ALGORITHM], options={"require": ["sub", "exp"]})
    return datos["sub"]
