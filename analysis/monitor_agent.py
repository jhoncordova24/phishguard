"""Agente de monitoreo de CPU y RAM (OE2, protocolo 4.9.3).

Muestrea cada segundo, marca la fase "basal" y luego pasa solo a "operacion", y envía lotes a
POST /telemetry/hardware. Toda muestra queda además en un CSV local.

    python analysis/monitor_agent.py --api-url http://192.168.1.50:8000 --pc-code PC-LYB-01
    python analysis/monitor_agent.py --mode server --basal-minutes 1 --operacion-minutes 1

IMPORTANTE: durante la fase basal la extensión debe estar DESACTIVADA (en modo server, sin
estaciones consultando). Se activa cuando el agente anuncia la fase de operación.

Medición programada (--programada): el agente queda esperando en segundo plano y mide solo
cuando el administrador programa una medición en el panel (página "Medición"), con las mismas
horas en todas las estaciones. La extensión 1.3.0 o superior se pausa sola durante la basal.

    python analysis/monitor_agent.py --programada --api-url http://192.168.1.50:8000 --pc-code PC-LYB-01
    python analysis/monitor_agent.py --programada --mode server
"""

import argparse
import csv
import json
import os
import re
import socket
import sys
import time
import traceback
from datetime import datetime, timedelta, timezone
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
POLL_S = 60         # medición programada: consulta al servidor y latido cada minuto
LOCK_PORTS = {"endpoint": 47831, "server": 47832}  # una sola copia del agente programado por PC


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


def register(client: httpx.Client, api_url: str, pc_code: str, quiet: bool = False) -> str | None:
    """Presenta esta PC al servidor (y sirve de latido en la medición programada).

    Devuelve el motivo si el servidor la rechaza (código ajeno, estación no registrada); None si
    quedó registrada o si no hubo red (se reintentará).
    """
    hostname, ip = identity(api_url)
    try:
        r = client.post(f"{api_url}/telemetry/stations/{pc_code}/agent",
                        json={"hostname": hostname, "ip_address": ip})
    except httpx.HTTPError:
        if not quiet:
            print("Aviso: no hay conexión con la API; se guardará en local y se reintentará.")
        return None
    detail = r.json().get("detail", "") if r.headers.get("content-type", "").startswith("application/json") else ""
    if r.status_code == 404 and str(detail).startswith("Estación no registrada"):
        return f"La estación {pc_code} no está registrada en el servidor."
    if r.status_code == 409:
        return f"No se inició la medición: {detail}"
    if quiet:
        return None
    if r.is_success:
        print(f"Equipo {hostname} ({ip or 'IP no detectada'}) registrado como {pc_code}.")
    else:  # servidor de una versión anterior: se mide igual, sin registrar el equipo
        print(f"Aviso: el servidor no registró el equipo (respuesta {r.status_code}).")
    return None


def measure(sender: Sender, sampler: Sampler, csv_path: Path, phase_of, announce, *,
            mode: str, pc_code: str | None, every_minute=None, progress: bool = True) -> None:
    """Muestrea cada segundo y envía por lotes.

    phase_of() dice en qué fase se está: "espera" (aún no empieza), "basal", "operacion", o None
    para terminar. every_minute(), si se da, se llama cada minuto; si devuelve False se detiene.
    """
    server = mode == "server"
    say = print if progress else log  # en segundo plano, cada línea del registro lleva su hora
    phase, buffered, missing = None, 0, 0
    sampler.sample()  # inicializa los contadores de CPU
    start = time.monotonic()
    tick, next_minute = start, start + POLL_S
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, CSV_FIELDS)
        writer.writeheader()
        try:
            while True:
                tick += SAMPLE_S
                time.sleep(max(0.0, tick - time.monotonic()))
                if time.monotonic() - tick > SAMPLE_S:  # tras una espera de red: no amontonar muestras
                    tick = time.monotonic()
                if every_minute and time.monotonic() >= next_minute:
                    next_minute = time.monotonic() + POLL_S
                    if not every_minute():
                        break
                current = phase_of()
                if current is None:
                    break
                if current == "espera":
                    sampler.sample()
                    continue
                if current != phase:
                    phase = current
                    announce(phase)
                values = sampler.sample()
                if values is None and not server and browser_open():
                    values = (0.0, 0.0)  # navegador abierto sin procesos de extensión
                if values is None:
                    # No se registra un cero: falsearía el promedio y el delta.
                    if missing == 0 or (progress and missing % 10 == 0):
                        say(("\n  " if progress else "") + "No hay procesos que medir "
                              + ("(¿está encendido uvicorn?)." if server else "(navegador cerrado)."))
                    missing += 1
                    continue
                if missing and not progress:
                    say("Procesos encontrados de nuevo; se sigue midiendo.")
                missing = 0
                row = {"recorded_at": datetime.now(timezone.utc).isoformat(),
                       "source_type": mode, "pc_code": pc_code, "phase": phase,
                       "cpu_pct": round(values[0], 3), "ram_mb": round(values[1], 2)}
                writer.writerow(row)
                f.flush()
                sender.queue.append(row)
                buffered += 1
                if progress:
                    print(f"\r[{phase:9}] {(time.monotonic() - start) / 60:6.1f} min  CPU {values[0]:6.2f} %  "
                          f"RAM {values[1]:9.1f} MB", end="", flush=True)
                if buffered >= BATCH:
                    sender.flush()
                    buffered = 0
        except KeyboardInterrupt:
            say("\nDetenido por el usuario.")
        sender.flush()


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

    if pc_code and (problem := register(sender.client, args.api_url, pc_code)):
        raise SystemExit(problem)

    basal_s = args.basal_minutes * 60
    end_s = basal_s + args.operacion_minutes * 60 if args.operacion_minutes else None
    print(f"Respaldo local: {csv_path}")
    print(f"FASE BASAL ({args.basal_minutes:g} min). "
          + ("No debe haber estaciones consultando." if server
             else "La extensión PhishGuard debe estar DESACTIVADA y el navegador abierto."))

    def phase_of():
        elapsed = time.monotonic() - t0
        if end_s is not None and elapsed > end_s + SAMPLE_S / 2:
            return None
        return "basal" if elapsed <= basal_s + SAMPLE_S / 2 else "operacion"

    def announce(phase):
        if phase == "operacion":
            print("\a\n*** FASE DE OPERACIÓN. "
                  + ("Inicie las consultas desde las estaciones. ***" if server
                     else "ACTIVE ahora la extensión PhishGuard. ***"))

    t0 = time.monotonic()
    measure(sender, Sampler(server_processes if server else browser_processes), csv_path,
            phase_of, announce, mode=args.mode, pc_code=pc_code)
    print("\nMonitoreo finalizado." + (" Quedan muestras pendientes: vuelva a ejecutar el agente "
                                       "para reenviarlas." if sender.queue else ""))


# --- Medición programada desde el panel ------------------------------------------------------

def log(message: str) -> None:
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {message}", flush=True)


def _utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def fetch_schedule(client: httpx.Client, api_url: str, server: bool):
    """(diferencia de reloj con el servidor, próxima medición o None); None si no hay red."""
    try:
        r = client.get(f"{api_url}/telemetry/schedule", params={"agent": "server"} if server else None)
        r.raise_for_status()
        data = r.json()
        offset = _utc(data["server_time"]) - datetime.now(timezone.utc)
    except (httpx.HTTPError, ValueError, KeyError):
        return None
    return offset, data.get("run")


def single_instance(mode: str) -> socket.socket:
    """Ocupa un puerto local: si ya está ocupado, otra copia del agente programado está corriendo."""
    lock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        lock.bind(("127.0.0.1", LOCK_PORTS[mode]))
        lock.listen(1)
    except OSError:
        raise SystemExit("Ya hay un agente de medición programada en ejecución en este equipo.") from None
    return lock


def log_to_file(origin: str) -> None:
    """Con pythonw (sin ventana) no hay consola: todo se escribe en un archivo."""
    path = DATA_DIR / f"programada_{origin}.log"
    if path.exists() and path.stat().st_size > 5 * 1024 ** 2:
        path.replace(path.with_suffix(".log.old"))
    sys.stdout = sys.stderr = path.open("a", encoding="utf-8", buffering=1)


def watch(args) -> None:
    server = args.mode == "server"
    pc_code = None if server else args.pc_code.upper()
    origin = "servidor" if server else pc_code
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if sys.stdout is None:
        log_to_file(origin)
    lock = single_instance(args.mode)  # noqa: F841 (se mantiene abierto mientras corre el agente)
    client = httpx.Client(timeout=5)
    started_file = DATA_DIR / f"programada_{origin}_iniciadas.json"
    started = set(json.loads(started_file.read_text())) if started_file.exists() else set()
    skipped, last_problem = set(), None  # None: aún no se informó el resultado del registro
    log(f"Agente de medición programada iniciado para {origin}, servidor {args.api_url}.")
    try:
        Sender(args.api_url, DATA_DIR / f"pendientes_{origin}.json").flush()
    except SystemExit as error:
        log(str(error))

    def heartbeat():
        """Latido del agente; devuelve lo que diga /telemetry/schedule (None sin red)."""
        nonlocal last_problem
        if pc_code:
            problem = register(client, args.api_url, pc_code, quiet=True) or ""
            if problem != last_problem:
                log(problem or f"Equipo registrado como {pc_code}.")
                last_problem = problem
        return fetch_schedule(client, args.api_url, server)

    while True:
        wait = POLL_S
        try:
            got = heartbeat()
            if got and got[1]:
                offset, run_info = got
                start, basal_end = _utc(run_info["start_at"]), _utc(run_info["basal_end"])
                end = _utc(run_info["end_at"])
                now = datetime.now(timezone.utc) + offset
                if now < start - timedelta(seconds=5):
                    wait = min(POLL_S, (start - timedelta(seconds=5) - now).total_seconds())
                elif now < end and (run_info["id"] in started or now < basal_end):
                    started.add(run_info["id"])
                    started_file.write_text(json.dumps(sorted(started)))
                    measure_run(args, run_info, offset, origin, pc_code, heartbeat)
                    continue
                elif now < end and run_info["id"] not in skipped:
                    skipped.add(run_info["id"])
                    log(f"Medición #{run_info['id']}: el agente arrancó después de la basal; "
                        "esta medición no se registra en este equipo.")
        except SystemExit as error:  # la API rechazó las muestras: se avisa y se sigue esperando
            log(str(error))
        except Exception:  # el agente vive en segundo plano: nunca debe morir por un error puntual
            log("Error inesperado:\n" + traceback.format_exc())
        time.sleep(max(1.0, wait))


def measure_run(args, run_info, offset, origin, pc_code, heartbeat) -> None:
    run_id = run_info["id"]
    start, basal_end = _utc(run_info["start_at"]), _utc(run_info["basal_end"])
    end = _utc(run_info["end_at"])
    clock = {"offset": offset}
    local = lambda t: (t - clock["offset"]).astimezone().strftime("%H:%M")  # noqa: E731
    log(f"Medición #{run_id}: basal {local(start)}-{local(basal_end)}, "
        f"operación hasta {local(end)} (hora de este equipo).")

    def phase_of():
        now = datetime.now(timezone.utc) + clock["offset"]
        return "espera" if now < start else "basal" if now < basal_end else "operacion" if now < end else None

    def still_scheduled() -> bool:
        got = heartbeat()
        if got is None:
            return True  # sin red se sigue midiendo con la última hora conocida
        clock["offset"] = got[0]
        if got[1] is None or got[1]["id"] != run_id:
            log(f"Medición #{run_id} cancelada por el administrador.")
            return False
        return True

    sender = Sender(args.api_url, DATA_DIR / f"pendientes_{origin}.json")
    csv_path = DATA_DIR / f"hardware_{origin}_medicion{run_id}_{datetime.now():%Y%m%d_%H%M%S}.csv"
    measure(sender, Sampler(server_processes if args.mode == "server" else browser_processes),
            csv_path, phase_of, lambda phase: log(f"Medición #{run_id}: fase {phase}."),
            mode=args.mode, pc_code=pc_code, every_minute=still_scheduled, progress=False)
    log(f"Medición #{run_id} terminada. Respaldo: {csv_path.name}"
        + (f"; {len(sender.queue)} muestras quedan pendientes de envío." if sender.queue else "."))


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
    parser.add_argument("--programada", action="store_true",
                        help="espera en segundo plano las mediciones programadas en el panel")
    args = parser.parse_args(argv)
    if args.mode == "endpoint" and not args.pc_code:
        parser.error("--pc-code es obligatorio en modo endpoint")
    if args.basal_minutes <= 0 or args.operacion_minutes < 0:
        parser.error("las duraciones deben ser positivas")
    args.api_url = args.api_url.rstrip("/")
    if args.programada:
        watch(args)
    else:
        run(args)


if __name__ == "__main__":
    sys.exit(main())
