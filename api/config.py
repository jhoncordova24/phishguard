"""Configuración de la API. Todo se puede sobrescribir con variables de entorno."""

import os
import secrets
from dataclasses import dataclass, field
from datetime import timedelta, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent

DEFAULT_ADMIN_PASSWORD = "Admin2026*"
DEFAULT_AUDITOR_PASSWORD = "Auditor2026*"

# Orígenes admitidos: la extensión, este equipo y las IP privadas de la red local
# (10/8, 172.16/12, 192.168/16), para abrir el panel con la IP del servidor.
_OCTETO = r"\.\d{1,3}"
DEFAULT_CORS_ORIGIN_REGEX = (
    r"(chrome-extension://[a-p]{32}|https?://(localhost|127\.0\.0\.1"
    rf"|10(?:{_OCTETO}){{3}}|192\.168(?:{_OCTETO}){{2}}|172\.(1[6-9]|2\d|3[01])(?:{_OCTETO}){{2}}"
    r")(:\d+)?)")

# Hora de Perú (UTC-5, sin horario de verano). Define qué es "un día" en reportes y filtros.
LOCAL_TZ = timezone(timedelta(hours=-5))

# Umbrales de la tesis (se cumplen si el valor es ESTRICTAMENTE menor).
UMBRAL_T_INF_MS = 50.0
UMBRAL_T_TOTAL_MS = 250.0
UMBRAL_DELTA_CPU_PCT = 5.0
UMBRAL_DELTA_RAM_MB = 150.0

# Umbral de decisión usado en la evaluación del modelo (OE1).
UMBRAL_PHISHING = 0.5


def _env(name: str, default: str) -> str:
    return os.environ.get(name) or default


@dataclass
class Settings:
    db_path: Path = field(default_factory=lambda: Path(
        _env("PHISHGUARD_DB_PATH", str(ROOT_DIR / "data" / "phishguard.db"))))
    model_path: Path = ROOT_DIR / "ml" / "models" / "best_model.joblib"
    model_card_path: Path = ROOT_DIR / "ml" / "models" / "model_card.json"
    admin_username: str = field(default_factory=lambda: _env("PHISHGUARD_ADMIN_USERNAME", "admin"))
    admin_password: str = field(default_factory=lambda: _env(
        "PHISHGUARD_ADMIN_PASSWORD", DEFAULT_ADMIN_PASSWORD))
    admin_full_name: str = field(default_factory=lambda: _env(
        "PHISHGUARD_ADMIN_FULL_NAME", "Administrador DTI"))
    auditor_password: str = field(default_factory=lambda: _env(
        "PHISHGUARD_AUDITOR_PASSWORD", DEFAULT_AUDITOR_PASSWORD))
    jwt_secret: str = field(default_factory=lambda: os.environ.get("PHISHGUARD_JWT_SECRET", ""))
    jwt_expire_minutes: int = field(default_factory=lambda: int(
        _env("PHISHGUARD_JWT_EXPIRE_MINUTES", "480")))
    # IP que no son de una PC (router o firewall que traduce direcciones), separadas por comas.
    # La puerta de enlace del servidor se detecta sola; esto es para casos adicionales.
    router_ips: str = field(default_factory=lambda: _env("PHISHGUARD_ROUTER_IPS", ""))
    # Anticipación mínima de una medición programada: las extensiones consultan la programación
    # cada 2 minutos; con 10 de margen la conocen también las PC que abren Chrome un poco después.
    measurement_lead_minutes: int = field(default_factory=lambda: int(
        _env("PHISHGUARD_MEASUREMENT_LEAD_MINUTES", "10")))
    cors_origin_regex: str = field(default_factory=lambda: _env(
        "PHISHGUARD_CORS_ORIGIN_REGEX",
        DEFAULT_CORS_ORIGIN_REGEX))

    def resolve_jwt_secret(self) -> str:
        """Usa el secreto del entorno o genera uno y lo guarda junto a la base de datos."""
        if not self.jwt_secret:
            ruta = self.db_path.parent / ".jwt_secret"
            ruta.parent.mkdir(parents=True, exist_ok=True)
            if not ruta.exists():
                ruta.write_text(secrets.token_hex(32), encoding="utf-8")
            self.jwt_secret = ruta.read_text(encoding="utf-8").strip()
        return self.jwt_secret
