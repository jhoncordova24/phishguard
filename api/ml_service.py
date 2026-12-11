"""Carga verificada del modelo (SHA-256) e inferencia con medición de T_inf."""

import hashlib
import io
import json
import time
from pathlib import Path
from urllib.parse import urlsplit

import joblib
import numpy as np

import features
from api.config import UMBRAL_PHISHING
from api.schemas import SUFIJOS_PROHIBIDOS


class ModelIntegrityError(RuntimeError):
    """El artefacto no coincide con su ficha: la API no debe arrancar."""


class MLService:
    def __init__(self, model_path: Path, model_card_path: Path):
        self.model_card = json.loads(Path(model_card_path).read_text(encoding="utf-8"))

        # Se leen los bytes UNA vez: lo que se verifica es exactamente lo que se carga.
        contenido = Path(model_path).read_bytes()
        self.sha256 = hashlib.sha256(contenido).hexdigest()
        esperado = self.model_card.get("sha256_modelo")
        if self.sha256 != esperado:
            raise ModelIntegrityError(
                f"SHA-256 del modelo no coincide (esperado {esperado}, obtenido {self.sha256})")
        if self.model_card.get("feature_names") != features.FEATURE_NAMES:
            raise ModelIntegrityError("El orden de atributos de features.py no coincide con la ficha")

        self.model = joblib.load(io.BytesIO(contenido))
        self.model_version = f"{self.model_card['algoritmo']}-{self.sha256[:12]}"

        # Calentamiento: evita que la primera petición real mida la inicialización interna.
        vacio = np.zeros((1, len(features.FEATURE_NAMES)), dtype=np.float64)
        for _ in range(10):
            self.model.predict_proba(vacio)

    def predict(self, url: str) -> tuple[int, float, float]:
        """Devuelve (predicción, P(phishing), t_inf_ms). Lanza URLInvalidaError."""
        atributos = features.extract_features(url)
        x = np.array([[atributos[n] for n in features.FEATURE_NAMES]], dtype=np.float64)

        inicio = time.perf_counter()
        probas = self.model.predict_proba(x)
        t_inf_ms = (time.perf_counter() - inicio) * 1000.0

        p = float(probas[0, 1])
        return int(p >= UMBRAL_PHISHING), p, t_inf_ms


def browser_host(url: str) -> str:
    """Host al que realmente navegaría el navegador. Lanza URLInvalidaError.

    Se usa para la lista blanca. A diferencia de features.normalize_url, NO decodifica
    %xx antes de separar el host: "https://google.com%2F@malo.com" va a malo.com, pero
    decodificado parecería google.com. Los navegadores además tratan "\\" como "/".
    """
    texto = url.strip().replace("\\", "/")
    if not features.has_scheme(texto.lower()):
        texto = "//" + texto
    try:
        host = (urlsplit(texto).hostname or "").rstrip(".")
    except ValueError as error:
        raise features.URLInvalidaError(f"No se pudo analizar la URL: {error}") from error
    if not host:
        raise features.URLInvalidaError("La URL no tiene un host reconocible")
    return host


def is_whitelisted(host: str, dominios: set[str]) -> bool:
    """True si el host es un dominio de la lista o un subdominio real (nunca por subcadena).

    Una entrada "www.sitio.pe" vale como "sitio.pe": el administrador suele copiarla así de la
    barra del navegador. No se recorta si lo que queda es un sufijo abierto a terceros.
    """
    raices = {d.removeprefix("www.") for d in dominios}
    dominios = dominios | {r for r in raices if "." in r and r not in SUFIJOS_PROHIBIDOS}
    etiquetas = host.split(".")
    return any(".".join(etiquetas[i:]) in dominios for i in range(len(etiquetas)))
