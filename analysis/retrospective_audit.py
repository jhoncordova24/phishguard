"""Auditoría retrospectiva (OE3): busca falsos negativos entre las URL que sí se cargaron.

Revisa los eventos "allowed" pendientes contra Google Safe Browsing v4 (si hay
GOOGLE_SAFE_BROWSING_API_KEY en .env) y contra la lista de PhishTank, y los marca como
confirmed_fn o verified_ok. "verified_ok" significa "no figura en las fuentes consultadas".

    python analysis/retrospective_audit.py --api-url http://localhost:8000 [--dry-run]

Credenciales: PHISHGUARD_AUDITOR_USERNAME / PHISHGUARD_AUDITOR_PASSWORD (en .env).
Google Safe Browsing recibe las URL consultadas.
"""

import argparse
import csv
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
PHISHTANK_CACHE = ROOT / "data" / "phishtank" / "online-valid.csv"
GSB_URL = "https://safebrowsing.googleapis.com/v4/threatMatches:find"
GSB_BATCH = 500


def normalize(url: str) -> str:
    """Comparación de URL completa (nunca por dominio): sin fragmento, host en minúsculas."""
    p = urlsplit(url.strip())
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path or "/", p.query, ""))


def load_phishtank(path: Path | None, max_age_h: float = 24) -> set[str] | None:
    """URL verificadas de PhishTank, o None si no hay lista disponible."""
    if path is None:
        path = PHISHTANK_CACHE
        fresh = path.exists() and time.time() - path.stat().st_mtime < max_age_h * 3600
        if not fresh:
            key = os.environ.get("PHISHTANK_APP_KEY")
            source = "http://data.phishtank.com/data/" + (f"{key}/" if key else "") + "online-valid.csv"
            try:
                r = httpx.get(source, follow_redirects=True, timeout=120,
                              headers={"User-Agent": "phishtank/phishguard-audit"})
                r.raise_for_status()
                if not r.text.startswith("phish_id,"):
                    raise ValueError("la respuesta no es el CSV esperado")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(r.content)
            except (httpx.HTTPError, ValueError) as error:
                # No se imprime la excepción: la URL puede llevar la clave.
                print(f"Aviso: no se pudo descargar PhishTank ({type(error).__name__}).")
    if not path.exists():
        return None
    with path.open(encoding="utf-8", newline="") as f:
        urls = {normalize(row["url"]) for row in csv.DictReader(f)}
    date = datetime.fromtimestamp(path.stat().st_mtime)
    print(f"PhishTank: {len(urls)} URL (lista del {date:%d/%m/%Y %H:%M}).")
    return urls or None


def check_safe_browsing(urls: list[str], key: str, client: httpx.Client) -> set[str]:
    """URL marcadas como ingeniería social. Lanza httpx.HTTPError si la consulta falla."""
    found = set()
    for i in range(0, len(urls), GSB_BATCH):
        r = client.post(GSB_URL, headers={"X-goog-api-key": key}, json={
            "client": {"clientId": "phishguard", "clientVersion": "1.0.0"},
            "threatInfo": {
                "threatTypes": ["SOCIAL_ENGINEERING"],
                "platformTypes": ["ANY_PLATFORM"],
                "threatEntryTypes": ["URL"],
                "threatEntries": [{"url": u} for u in urls[i:i + GSB_BATCH]],
            },
        })
        r.raise_for_status()
        found.update(m["threat"]["url"] for m in r.json().get("matches", []))
    return found


def pending_events(api: httpx.Client) -> list[dict]:
    """Se leen todas las páginas ANTES de modificar nada, para no saltarse eventos."""
    events, page = [], 1
    while True:
        r = api.get("/events", params={"action": "allowed", "audit_status": "pending",
                                       "page": page, "page_size": 500})
        r.raise_for_status()
        data = r.json()
        events += data["items"]
        if page * 500 >= data["total"] or not data["items"]:
            return list({e["id"]: e for e in events}.values())
        page += 1


def classify(url: str, phishtank: set[str] | None, gsb: set[str] | None) -> tuple[str, str]:
    """(audit_status, audit_source). Una fuente None no se consultó."""
    hits = []
    if gsb is not None and url in gsb:
        hits.append("Google Safe Browsing v4")
    if phishtank is not None and normalize(url) in phishtank:
        hits.append("PhishTank")
    if hits:
        return "confirmed_fn", " + ".join(hits)
    consulted = [n for n, s in (("Google Safe Browsing v4", gsb), ("PhishTank", phishtank)) if s is not None]
    return "verified_ok", "Sin coincidencias en " + " + ".join(consulted)


def main() -> None:
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--api-url", default=os.environ.get("PHISHGUARD_API_URL", "http://localhost:8000"))
    parser.add_argument("--min-age-hours", type=float, default=24,
                        help="ignora eventos más recientes: las listas tardan en registrar un sitio")
    parser.add_argument("--phishtank-file", type=Path, help="CSV descargado a mano")
    parser.add_argument("--dry-run", action="store_true", help="muestra el resultado sin guardarlo")
    args = parser.parse_args()

    password = os.environ.get("PHISHGUARD_AUDITOR_PASSWORD")
    if not password:
        sys.exit("Defina PHISHGUARD_AUDITOR_PASSWORD en el entorno o en .env")
    if args.phishtank_file and not args.phishtank_file.exists():
        sys.exit(f"No existe {args.phishtank_file}")

    with httpx.Client(base_url=args.api_url.rstrip("/"), timeout=30) as api:
        r = api.post("/auth/login", json={
            "username": os.environ.get("PHISHGUARD_AUDITOR_USERNAME", "auditor"), "password": password})
        if r.status_code != 200:
            sys.exit(f"No se pudo iniciar sesión ({r.status_code}).")
        api.headers["Authorization"] = f"Bearer {r.json()['access_token']}"

        events = pending_events(api)
        limit = datetime.now(timezone.utc) - timedelta(hours=args.min_age_hours)
        ready = [e for e in events if datetime.fromisoformat(e["created_at"]) <= limit]
        print(f"Pendientes: {len(events)}; con antigüedad suficiente: {len(ready)}.")
        if not ready:
            return

        phishtank = load_phishtank(args.phishtank_file)
        gsb = None
        key = os.environ.get("GOOGLE_SAFE_BROWSING_API_KEY")
        if key:
            try:
                with httpx.Client(timeout=30) as client:
                    gsb = check_safe_browsing(sorted({e["url"] for e in ready}), key, client)
            except httpx.HTTPError as error:
                # Con la clave configurada, una auditoría a medias no se da por válida.
                sys.exit(f"Falló Google Safe Browsing ({error}). No se modificó ningún evento.")
        else:
            print("Sin GOOGLE_SAFE_BROWSING_API_KEY: solo se usa PhishTank.")
        if phishtank is None and gsb is None:
            sys.exit("No hay ninguna fuente de verificación disponible. No se modificó ningún evento.")

        totals = {"confirmed_fn": 0, "verified_ok": 0}
        for event in ready:
            status, source = classify(event["url"], phishtank, gsb)
            totals[status] += 1
            if status == "confirmed_fn":
                print(f"  FALSO NEGATIVO #{event['id']} {event['pc_code']} {event['domain']} ({source})")
            if not args.dry_run:
                api.patch(f"/events/{event['id']}/audit",
                          json={"audit_status": status, "audit_source": source}).raise_for_status()
        print(f"{'(simulación) ' if args.dry_run else ''}Falsos negativos: {totals['confirmed_fn']}; "
              f"verificados sin coincidencias: {totals['verified_ok']}.")


if __name__ == "__main__":
    main()
