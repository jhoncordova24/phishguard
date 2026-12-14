"""Datos iniciales. Cada tabla se siembra SOLO si está vacía, así reiniciar la API
no revive estaciones o dominios que el administrador haya eliminado."""

import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.config import DEFAULT_ADMIN_PASSWORD, DEFAULT_AUDITOR_PASSWORD, Settings
from api.models import AdminUser, Station, WhitelistDomain
from api.security import hash_password

log = logging.getLogger("phishguard")

# (sede, prefijo, cantidad). Distribución de las 21 estaciones según la Tabla X de la tesis.
# Los usuarios y áreas reales se asignan con PUT /stations/{id}.
DISTRIBUCION_ESTACIONES = [
    ("Oficinas LYB", "PC-LYB", 13),
    ("Tienda Piura", "PC-PIU", 5),
    ("Tienda Grau", "PC-GRA", 3),
]

WHITELIST_INICIAL = [
    ("google.com", "Buscador y servicios de Google"),
    ("youtube.com", "Video"),
    ("microsoft.com", "Microsoft"),
    ("office.com", "Microsoft 365"),
    ("live.com", "Cuentas Microsoft"),
    ("whatsapp.com", "Mensajería"),
    ("wikipedia.org", "Enciclopedia"),
    ("github.com", "Repositorios de código"),
    ("sunat.gob.pe", "SUNAT"),
    ("reniec.gob.pe", "RENIEC"),
    ("sunarp.gob.pe", "SUNARP"),
    ("essalud.gob.pe", "EsSalud"),
    ("bcrp.gob.pe", "Banco Central de Reserva del Perú"),
    ("sbs.gob.pe", "Superintendencia de Banca y Seguros"),
    ("bn.com.pe", "Banco de la Nación"),
    ("viabcp.com", "BCP"),
    ("interbank.pe", "Interbank"),
    ("bbva.pe", "BBVA Perú"),
    ("scotiabank.com.pe", "Scotiabank Perú"),
    ("bcp.com.pe", "BCP"),
    ("gmail.com", "Correo de Google"),
    ("outlook.com", "Correo de Microsoft"),
    ("elcomercio.pe", "Diario El Comercio"),
    ("rpp.pe", "RPP Noticias"),
]


def _vacia(db: Session, modelo) -> bool:
    return db.scalar(select(func.count()).select_from(modelo)) == 0


def seed_database(db: Session, settings: Settings) -> None:
    if _vacia(db, AdminUser):
        db.add(AdminUser(
            username=settings.admin_username,
            full_name=settings.admin_full_name,
            password_hash=hash_password(settings.admin_password),
            role="admin_dti",
        ))
        if settings.admin_password == DEFAULT_ADMIN_PASSWORD:
            log.warning("Administrador creado con la contraseña por defecto: "
                        "defina PHISHGUARD_ADMIN_PASSWORD antes del despliegue.")
    # El auditor se crea si falta (también en bases ya sembradas); no hay endpoint que borre usuarios.
    db.flush()
    if db.scalar(select(AdminUser).where((AdminUser.role == "auditor")
                                         | (AdminUser.username == "auditor"))) is None:
        db.add(AdminUser(username="auditor", full_name="Auditor",
                         password_hash=hash_password(settings.auditor_password), role="auditor"))
        if settings.auditor_password == DEFAULT_AUDITOR_PASSWORD:
            log.warning("Auditor creado con la contraseña por defecto: "
                        "defina PHISHGUARD_AUDITOR_PASSWORD antes del despliegue.")
    if _vacia(db, Station):
        for sede, prefijo, cantidad in DISTRIBUCION_ESTACIONES:
            for n in range(1, cantidad + 1):
                db.add(Station(pc_code=f"{prefijo}-{n:02d}", branch=sede))
    if _vacia(db, WhitelistDomain):
        for dominio, descripcion in WHITELIST_INICIAL:
            db.add(WhitelistDomain(domain=dominio, description=descripcion, added_by="seed"))
    db.commit()


def sync_whitelist(db: Session) -> list[str]:
    """Agrega los dominios iniciales que falten en una base ya sembrada. Solo a pedido,
    porque vuelve a incluir los que el administrador hubiera eliminado."""
    existentes = set(db.scalars(select(WhitelistDomain.domain)))
    nuevos = [(d, t) for d, t in WHITELIST_INICIAL if d not in existentes]
    db.add_all(WhitelistDomain(domain=d, description=t, added_by="seed") for d, t in nuevos)
    db.commit()
    return [d for d, _ in nuevos]


if __name__ == "__main__":  # python -m api.seed --sync-whitelist
    import sys

    from api.database import Base, build_engine, build_session_factory, migrate

    if sys.argv[1:] != ["--sync-whitelist"]:
        sys.exit("Uso: python -m api.seed --sync-whitelist")
    motor = build_engine(Settings().db_path)
    Base.metadata.create_all(motor)
    migrate(motor)
    with build_session_factory(motor)() as sesion:
        print("Dominios agregados:", ", ".join(sync_whitelist(sesion)) or "ninguno")
