"""Agente de monitoreo de CPU y RAM (OE2, protocolo 4.9.3).

Muestrea cada segundo, marca la fase "basal" y luego pasa solo a "operacion", y envía lotes a
POST /telemetry/hardware. Toda muestra queda además en un CSV local.

    python analysis/monitor_agent.py --api-url http://192.168.1.50:8000 --pc-code PC-LYB-01
    python analysis/monitor_agent.py --mode server --basal-minutes 1 --operacion-minutes 1

IMPORTANTE: durante la fase basal la extensión debe estar DESACTIVADA (en modo server, sin
estaciones consultando). Se activa cuando el agente anuncia la fase de operación.
"""

import argparse
import csv
import json
import os
import re
import socket
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import psutil

BROWSERS = {"chrome.exe", "msedge.exe", "chrome", "msedge"}
SAMPLE_S = 1.0
BATCH = 10      # muestras por envío (10 s)
MAX_BATCH = 600  # límite de la API, al reenviar lo acumulado sin red
DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "monitor"
CSV_FIELDS = ["recorded_at", "source_type", "pc_code", "phase", "cpu_pct", "ram_mb"]


def browser_processes() -> list[psutil.Process]:
    """Solo los procesos de Chrome/Edge lanzados con --extension-process (sin las pestañas)."""
    found = []
    # Sin cpu_percent en los atributos: reiniciaría el contador que Sampler lee después.
    for p in psutil.process_iter(["name", "cmdline"]):
        try:
            if (p.info["name"] or "").lower() in BROWSERS \
                    and "--extension-process" in (p.info["cmdline"] or []):
                found.append(p)
        except (psutil.AccessDenied, psutil.NoSuchProcess):
            continue
    return found


def browser_open() -> bool:
    return any((p.info["name"] or "").lower() in BROWSERS for p in psutil.process_iter(["name"]))


def server_processes() -> list[psutil.Process]:
    """Procesos de uvicorn que sirven api.main, con sus hijos (--workers / --reload)."""
    found = {}
    for p in psutil.process_iter(["name", "cmdline"]):
        line = " ".join(p.info["cmdline"] or [])
        name = (p.info["name"] or "").lower()
        if p.pid != os.getpid() and "uvicorn" in line and "api.main" in line \
                and name.startswith(("python", "uvicorn")):
            try:
                for q in [p, *p.children(recursive=True)]:
                    found[q.pid] = q
            except psutil.Error:
                continue
    return list(found.values())


class Sampler:
    def __init__(self, finder):
        self.finder = finder
        self.cache: dict[int, psutil.Process] = {}  # cpu_percent necesita el mismo objeto

    def sample(self) -> tuple[float, float] | None:
        """(%CPU del total de la máquina, RAM RSS en MB). None si no hay procesos."""
        current, cpu, rss, count = {}, 0.0, 0, 0
        for found in self.finder():
            known = self.cache.get(found.pid)
            proc = known if known == found else found  # == compara pid y hora de creación
            try:
                cpu += proc.cpu_percent(None)  # la primera lectura de un proceso es 0
                rss += proc.memory_info().rss
            except psutil.Error:
                continue
            current[proc.pid] = proc
            count += 1
        self.cache = current
        if not count:
            return None
        return min(cpu / psutil.cpu_count(), 100.0), rss / 1024 ** 2


class Sender:
    def __init__(self, api_url: str, pending_file: Path):
        self.url = f"{api_url}/telemetry/hardware"
        self.pending_file = pending_file
        self.client = httpx.Client(timeout=5)
        self.queue: list[dict] = []
        if pending_file.exists():
            self.queue = json.loads(pending_file.read_text(encoding="utf-8"))
            print(f"Se reenviarán {len(self.queue)} muestras pendientes de una sesión anterior.")

    def flush(self) -> None:
        while self.queue:
            batch = self.queue[:MAX_BATCH]
            try:
                r = self.client.post(self.url, json=batch)
                r.raise_for_status()
            except httpx.HTTPStatusError as error:
                if error.response.status_code < 500:
                    # Reintentar no lo arregla (estación no registrada, datos inválidos).
                    raise SystemExit(f"La API rechazó las muestras: {error.response.text}") from None
                return self._save(f"error {error.response.status_code} del servidor")
            except httpx.HTTPError as error:
                return self._save(f"sin red ({type(error).__name__})")
            del self.queue[:len(batch)]
        self.pending_file.unlink(missing_ok=True)

    def _save(self, reason: str) -> None:
        self.pending_file.write_text(json.dumps(self.queue), encoding="utf-8")
        print(f"\n  Aviso: {reason}; {len(self.queue)} muestras en espera.")


def identity(api_url: str) -> tuple[str, str | None]:
    """Nombre de Windows de esta PC y su IP local (la de la tarjeta que llega al servidor).

    El servidor no puede verla si hay un router de por medio, y el navegador no la expone.
    Conectar un socket UDP no envía nada: solo pregunta al sistema qué interfaz usaría.
    """
    name = re.sub(r"[^A-Za-z0-9._-]", "-", socket.gethostname())[:128] or "sin-nombre"
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((urlsplit(api_url).hostname or "localhost", 80))
            ip = s.getsockname()[0]
    except OSError:
        ip = None
    return name, ip if ip and not ip.startswith("127.") else None


def register(client: httpx.Client, api_url: str, pc_code: str) -> None:
    """Presenta esta PC al servidor antes de medir. Se detiene si el código no le corresponde."""
    hostname, ip = identity(api_url)
    try:
        r = client.post(f"{api_url}/telemetry/stations/{pc_code}/agent",
                        json={"hostname": hostname, "ip_address": ip})
    except httpx.HTTPError:
        print("Aviso: no hay conexión con la API; se guardará en local y se reintentará.")
        return
    detail = r.json().get("detail", "") if r.headers.get("content-type", "").startswith("application/json") else ""
    if r.status_code == 404 and str(detail).startswith("Estación no registrada"):
        raise SystemExit(f"La estación {pc_code} no está registrada en el servidor.")
    if r.status_code == 409:
        raise SystemExit(f"No se inició la medición: {detail}")
    if r.is_success:
        print(f"Equipo {hostname} ({ip or 'IP no detectada'}) registrado como {pc_code}.")
    else:  # servidor de una versión anterior: se mide igual, sin registrar el equipo
        print(f"Aviso: el servidor no registró el equipo (respuesta {r.status_code}).")


def run(args) -> None:
    server = args.mode == "server"
    pc_code = None if server else args.pc_code.upper()
    origin = "servidor" if server else pc_code
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = DATA_DIR / f"hardware_{origin}_{datetime.now():%Y%m%d_%H%M%S}.csv"
    sender = Sender(args.api_url, DATA_DIR / f"pendientes_{origin}.json")
    if args.reenviar_pendientes:  # sin muestrear: no agrega datos a ninguna fase
        total = len(sender.queue)
        sender.flush()
        print(f"Pendientes enviadas: {total - len(sender.queue)} de {total}.")
        return

    if pc_code:
        register(sender.client, args.api_url, pc_code)

    sampler = Sampler(server_processes if server else browser_processes)
    sampler.sample()  # inicializa los contadores de CPU

    basal_s = args.basal_minutes * 60
    end_s = basal_s + args.operacion_minutes * 60 if args.operacion_minutes else None
    print(f"Respaldo local: {csv_path}")
    print(f"FASE BASAL ({args.basal_minutes:g} min). "
          + ("No debe haber estaciones consultando." if server
             else "La extensión PhishGuard debe estar DESACTIVADA y el navegador abierto."))

    phase, buffered, missing = "basal", 0, 0
    start = time.monotonic()
    tick = start
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, CSV_FIELDS)
        writer.writeheader()
        try:
            while True:
                tick += SAMPLE_S
                time.sleep(max(0.0, tick - time.monotonic()))
                elapsed = time.monotonic() - start
                if end_s is not None and elapsed > end_s + SAMPLE_S / 2:
                    break
                if phase == "basal" and elapsed > basal_s + SAMPLE_S / 2:
                    phase = "operacion"
                    print("\a\n*** FASE DE OPERACIÓN. "
                          + ("Inicie las consultas desde las estaciones. ***" if server
                             else "ACTIVE ahora la extensión PhishGuard. ***"))
                values = sampler.sample()
                if values is None and not server and browser_open():
                    values = (0.0, 0.0)  # navegador abierto sin procesos de extensión
                if values is None:
                    # No se registra un cero: falsearía el promedio y el delta.
                    if missing % 10 == 0:
                        print("\n  No hay procesos que medir "
                              + ("(¿está encendido uvicorn?)." if server else "(abra el navegador)."))
                    missing += 1
                    continue
                missing = 0
                row = {"recorded_at": datetime.now(timezone.utc).isoformat(),
                       "source_type": args.mode, "pc_code": pc_code, "phase": phase,
                       "cpu_pct": round(values[0], 3), "ram_mb": round(values[1], 2)}
                writer.writerow(row)
                f.flush()
                sender.queue.append(row)
                buffered += 1
                print(f"\r[{phase:9}] {elapsed / 60:6.1f} min  CPU {values[0]:6.2f} %  "
                      f"RAM {values[1]:9.1f} MB", end="", flush=True)
                if buffered >= BATCH:
                    sender.flush()
                    buffered = 0
        except KeyboardInterrupt:
            print("\nDetenido por el usuario.")
        sender.flush()
    print("\nMonitoreo finalizado." + (" Quedan muestras pendientes: vuelva a ejecutar el agente "
                                       "para reenviarlas." if sender.queue else ""))


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--api-url", default="http://localhost:8000")
    parser.add_argument("--pc-code", help="obligatorio en modo endpoint")
    parser.add_argument("--mode", choices=["endpoint", "server"], default="endpoint")
    parser.add_argument("--basal-minutes", type=float, default=30)
    parser.add_argument("--operacion-minutes", type=float, default=60, help="0 = continuo")
    parser.add_argument("--reenviar-pendientes", action="store_true",
                        help="solo envía las muestras que quedaron sin red, sin medir")
    args = parser.parse_args(argv)
    if args.mode == "endpoint" and not args.pc_code:
        parser.error("--pc-code es obligatorio en modo endpoint")
    if args.basal_minutes <= 0 or args.operacion_minutes < 0:
        parser.error("las duraciones deben ser positivas")
    args.api_url = args.api_url.rstrip("/")
    run(args)


if __name__ == "__main__":
    sys.exit(main())
