"""Pruebas de la API. Usan una base de datos temporal, nunca data/phishguard.db."""

import csv
import hashlib
import io
import json
import shutil
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from api.config import Settings
from api.main import create_app
from api.metrics import kpis, latency_stats, resource_delta
from api.ml_service import MLService, ModelIntegrityError, browser_host, is_whitelisted
from api.models import AdminUser, NavigationEvent, Station
from api.security import create_token

CLAVE = "Clave-de-prueba-1*"
SECRETO = "s" * 40
URL_PHISHING = "https://paypal.com.account-verify-security.xyz/login/confirm?user=1&token=abc"


@pytest.fixture
def settings(tmp_path):
    return Settings(db_path=tmp_path / "test.db", admin_username="admin",
                    admin_password=CLAVE, jwt_secret=SECRETO)


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as c:
        yield c


@pytest.fixture
def auth(client):
    r = client.post("/auth/login", json={"username": "admin", "password": CLAVE})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def analizar(client, url, pc="PC-LYB-01", **extra):
    r = client.post("/predict", json={"url": url, "pc_code": pc, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def insertar(client, accion, auditoria="pending", fecha=None, **campos):
    """Inserta un evento directo, para probar indicadores sin depender del modelo."""
    with client.app.state.session_factory() as db:
        e = NavigationEvent(
            station_id=1, url="http://x.test/a", domain="x.test",
            prediction=int(accion == "blocked"), action_taken=accion, model_version="t",
            audit_status=auditoria, **({"created_at": fecha} if fecha else {}), **campos)
        db.add(e)
        db.commit()
        return e.id


# --- Integridad del modelo ---------------------------------------------------

def test_sha256_coincide_con_la_ficha(client, settings):
    real = hashlib.sha256(settings.model_path.read_bytes()).hexdigest()
    ficha = json.loads(settings.model_card_path.read_text(encoding="utf-8"))
    info = client.get("/model-info").json()
    assert real == ficha["sha256_modelo"] == info["sha256"]
    assert info["sha256_verified"] is True
    assert info["metrics"] == ficha["metricas_test"]
    assert client.get("/health").json()["status"] == "ok"


def test_modelo_alterado_no_se_carga(tmp_path, settings, monkeypatch):
    alterado = tmp_path / "modelo.joblib"
    shutil.copy(settings.model_path, alterado)
    alterado.write_bytes(alterado.read_bytes() + b"x")
    monkeypatch.setattr("api.ml_service.joblib.load", lambda *_: pytest.fail("no debía cargarse"))
    with pytest.raises(ModelIntegrityError):
        MLService(alterado, settings.model_card_path)


# --- Base de datos -----------------------------------------------------------

def test_pragmas_y_seeder_idempotente(settings):
    for _ in range(2):  # arrancar dos veces no duplica nada
        with TestClient(create_app(settings)) as c:
            with c.app.state.session_factory() as db:
                assert db.execute(text("PRAGMA journal_mode")).scalar() == "wal"
                assert db.execute(text("PRAGMA foreign_keys")).scalar() == 1
                assert db.execute(text("SELECT COUNT(*) FROM stations")).scalar() == 21
                por_sede = db.execute(text("SELECT branch, COUNT(*) FROM stations GROUP BY branch"))
                assert dict(por_sede.all()) == {
                    "Oficinas LYB": 13, "Tienda Piura": 5, "Tienda Grau": 3}
                assert db.execute(text("SELECT COUNT(*) FROM admin_users")).scalar() == 2


# --- Autenticación -----------------------------------------------------------

@pytest.mark.parametrize("ruta", ["/dashboard/summary", "/dashboard/oe2-performance", "/stations",
                                  "/whitelist", "/events", "/reports/export.csv"])
def test_rutas_protegidas(client, ruta):
    assert client.get(ruta).status_code == 401
    assert client.get(ruta, headers={"Authorization": "Bearer falso"}).status_code == 401


def test_login_incorrecto(client):
    r = client.post("/auth/login", json={"username": "admin", "password": "no"})
    assert r.status_code == 401


# --- Predicción y lista blanca -----------------------------------------------

def test_predict_registra_evento_y_estacion(client, auth):
    r = analizar(client, URL_PHISHING, ip_address="192.168.1.20", t_ext_ms=3.5)
    assert r["prediction"] == int(r["probability"] >= 0.5) == 1
    assert r["action"] == "blocked"
    assert r["t_inf_ms"] > 0 and r["t_ext_ms"] == 3.5
    estacion = client.get("/stations/1", headers=auth).json()
    assert estacion["ip_address"] == "192.168.1.20" and estacion["last_seen_at"]
    assert client.get("/events", headers=auth).json()["total"] == 1


def test_predict_errores(client):
    def codigo(url, pc="PC-LYB-01"):
        return client.post("/predict", json={"url": url, "pc_code": pc}).status_code

    assert codigo("http://localhost/x") == 422
    assert codigo("http://[::1") == 422
    assert codigo(URL_PHISHING, "PC-NOEXISTE") == 404


@pytest.mark.parametrize("url", ["https://es.wikipedia.org/wiki/Phishing",
                                 "https://github.com/org/repo/blob/main/a.py",
                                 "https://www.sunat.gob.pe/menu?x=1"])
def test_whitelist(client, auth, url):
    r = analizar(client, url)
    assert (r["action"], r["prediction"]) == ("whitelisted", 0)
    assert r["t_inf_ms"] is None and r["probability"] is None
    assert client.get("/events", headers=auth).json()["total"] == 1


@pytest.mark.parametrize("url", [
    URL_PHISHING,
    "https://google.com@evil.xyz/a",
    "https://google.com%2F@evil.xyz/a",
    "https://evil.xyz\\@google.com/a",
    "https://notgoogle.com/a",
    "https://google.com.evil.xyz/a",
])
def test_whitelist_no_se_puede_enganar(url):
    assert not is_whitelisted(browser_host(url), {"google.com", "paypal.com"})


def test_whitelist_entrada_con_www_cubre_el_dominio():
    lista = {"www.falabella.com.pe"}
    for host in ("falabella.com.pe", "www.falabella.com.pe", "tienda.falabella.com.pe"):
        assert is_whitelisted(host, lista)
    assert not is_whitelisted("malofalabella.com.pe", lista)
    # Quitar "www." nunca debe autorizar un sufijo completo.
    assert not is_whitelisted("malo.gob.pe", {"www.gob.pe"})
    assert not is_whitelisted("malo.com", {"www.com"})


def test_crud_whitelist(client, auth):
    r = client.post("/whitelist", headers=auth, json={"domain": "Mi-Proveedor.pe"})
    assert r.status_code == 201 and r.json()["domain"] == "mi-proveedor.pe"
    item = r.json()["id"]
    assert analizar(client, "https://mi-proveedor.pe/x")["action"] == "whitelisted"
    repetido = client.post("/whitelist", headers=auth, json={"domain": "mi-proveedor.pe"})
    assert repetido.status_code == 409
    for malo in ("https://a.com/x", "gob.pe", "github.io", "com"):
        assert client.post("/whitelist", headers=auth, json={"domain": malo}).status_code == 422
    editado = client.put(f"/whitelist/{item}", headers=auth, json={"domain": "otro.pe"})
    assert editado.json()["domain"] == "otro.pe"
    assert client.delete(f"/whitelist/{item}", headers=auth).status_code == 204


# --- Telemetría --------------------------------------------------------------

def test_tiempos_del_cliente_una_sola_vez(client, auth):
    eid = analizar(client, URL_PHISHING)["event_id"]
    cuerpo = {"t_com_ms": 10, "t_act_ms": 5, "t_total_ms": 40}
    ruta = f"/telemetry/events/{eid}/client-timing"
    assert client.patch(ruta, json=cuerpo).status_code == 200
    assert client.patch(ruta, json=cuerpo).status_code == 409
    assert client.patch("/telemetry/events/999/client-timing", json=cuerpo).status_code == 404
    assert client.get("/events", headers=auth).json()["items"][0]["t_total_ms"] == 40


def test_hardware_y_oe2(client, auth):
    for fase, cpu, ram in [("basal", 10, 4000), ("operacion", 12, 4100)]:
        assert client.post("/telemetry/hardware", json={
            "source_type": "endpoint", "pc_code": "PC-LYB-01", "phase": fase,
            "cpu_pct": cpu, "ram_mb": ram}).status_code == 201
    client.post("/telemetry/hardware",
                json={"source_type": "server", "phase": "basal", "cpu_pct": 1, "ram_mb": 100})
    assert client.post("/telemetry/hardware", json={
        "source_type": "endpoint", "phase": "basal", "cpu_pct": 1, "ram_mb": 1}).status_code == 422
    insertar(client, "blocked", t_inf_ms=1.0, t_total_ms=300.0)

    datos = client.get("/dashboard/oe2-performance", headers=auth).json()
    pc = next(s for s in datos["stations"] if s["pc_code"] == "PC-LYB-01")
    assert pc["delta_cpu_pct"]["delta"] == 2 and pc["delta_cpu_pct"]["ok"] is True
    assert pc["delta_ram_mb"]["delta"] == 100 and pc["delta_ram_mb"]["ok"] is True
    assert pc["t_inf"]["avg_ok"] is True and pc["t_total"]["avg_ok"] is False
    assert datos["server"]["delta_cpu_pct"]["delta"] is None  # falta la fase de operación
    assert datos["total_stations"] == len(datos["stations"]) == 1  # sin actividad no aparecen


def test_total_stations_cuenta_solo_las_operativas(client, auth):
    def total(**params):
        datos = client.get("/dashboard/oe2-performance", headers=auth, params=params).json()
        lista = client.get("/stations", headers=auth, params={"connected": True}).json()
        codigos = [s["pc_code"] for s in datos["stations"]]
        assert codigos == [s["pc_code"] for s in lista]
        assert datos["total_stations"] == len(codigos)
        return datos["total_stations"]

    assert total() == 0
    analizar(client, URL_PHISHING, pc="PC-LYB-02")  # last_seen_at y evento: cuenta una vez
    insertar(client, "allowed")  # solo evento (estación 1)
    assert client.post("/telemetry/hardware", json={  # solo hardware
        "source_type": "endpoint", "pc_code": "PC-GRA-03", "phase": "basal",
        "cpu_pct": 1, "ram_mb": 10}).status_code == 201
    assert total() == 3
    assert total(date_from="2020-01-01", date_to="2020-01-01") == 3
    assert len(client.get("/stations", headers=auth).json()) == 21  # no se borra nada


def test_hardware_en_lote_y_consulta_de_estacion(client):
    muestra = {"source_type": "endpoint", "pc_code": "pc-lyb-01", "phase": "basal",
               "cpu_pct": 1, "ram_mb": 10, "recorded_at": "2026-11-10T10:00:00-05:00"}
    r = client.post("/telemetry/hardware", json=[muestra, {**muestra, "phase": "operacion"}])
    assert r.status_code == 201 and r.json() == {"inserted": 2}
    with client.app.state.session_factory() as db:
        hora = db.execute(text("SELECT recorded_at FROM hardware_metrics LIMIT 1")).scalar()
        assert hora.startswith("2026-11-10 15:00:00")
    malo = [muestra, {**muestra, "pc_code": "PC-NOEXISTE"}]
    assert client.post("/telemetry/hardware", json=malo).status_code == 404
    assert client.post("/telemetry/hardware", json=[]).status_code == 422
    sin_zona = {**muestra, "recorded_at": "2026-11-10T10:00:00"}
    assert client.post("/telemetry/hardware", json=sin_zona).status_code == 422
    assert client.get("/telemetry/stations/pc-gra-03").json()["branch"] == "Tienda Grau"
    assert client.get("/telemetry/stations/PC-GRAU-03").status_code == 404


def test_auditor_sembrado_y_lista_ampliada(client):
    r = client.post("/auth/login", json={"username": "auditor", "password": "Auditor2026*"})
    assert r.status_code == 200 and r.json()["role"] == "auditor"
    cabecera = {"Authorization": f"Bearer {r.json()['access_token']}"}
    dominios = {d["domain"] for d in client.get("/whitelist", headers=cabecera).json()}
    assert {"sunat.gob.pe", "reniec.gob.pe", "essalud.gob.pe",
            "bcp.com.pe", "gmail.com", "outlook.com", "rpp.pe"} <= dominios
    assert "gob.pe" not in dominios
    nuevo = client.post("/whitelist", headers=cabecera, json={"domain": "x.pe"})
    assert nuevo.status_code == 403


def test_umbrales_estrictos_y_p95():
    assert latency_stats([50.0], 50.0)["avg_ok"] is False
    assert latency_stats(list(range(1, 101)), 250)["p95_ms"] == pytest.approx(95.05)
    muestras = [SimpleNamespace(phase="basal", cpu_pct=10),
                SimpleNamespace(phase="operacion", cpu_pct=15)]
    assert resource_delta(muestras, "cpu_pct", 5.0)["ok"] is False


# --- TIP, dashboard, auditoría y exportación ---------------------------------

def test_tip_sin_intentos():
    assert kpis([])["tip_pct"] == 0.0


def test_tip_resumen_y_auditoria(client, auth):
    for _ in range(3):
        insertar(client, "blocked", t_inf_ms=2.0)
    permitido = insertar(client, "allowed", t_inf_ms=4.0)
    insertar(client, "allowed")
    bloqueado = insertar(client, "blocked")

    def auditar(eid, estado):
        return client.patch(f"/events/{eid}/audit", headers=auth,
                            json={"audit_status": estado, "audit_source": "DTI"}).status_code

    assert auditar(bloqueado, "confirmed_fn") == 422
    assert auditar(permitido, "confirmed_fp") == 422
    assert auditar(permitido, "confirmed_fn") == 200

    datos = client.get("/dashboard/summary", headers=auth).json()
    g = datos["global"]
    assert (g["total_urls"], g["blocked_count"], g["ip_count"], g["tiw_count"]) == (6, 4, 1, 5)
    assert g["tip_pct"] == pytest.approx(20.0)
    assert g["avg_t_inf_ms"] == pytest.approx(2.5)
    assert datos["by_branch"]["Oficinas LYB"]["tip_pct"] == pytest.approx(20.0)
    assert datos["by_branch"]["Tienda Grau"]["tip_pct"] == 0.0
    assert len(datos["recent_alerts"]) == 4

    assert auditar(bloqueado, "confirmed_fp") == 200
    g = client.get("/dashboard/summary", headers=auth).json()["global"]
    assert g["tiw_count"] == 5 and g["confirmed_fp_count"] == 1
    assert g["tip_pct_excluding_fp"] == pytest.approx(25.0)


def test_dias_en_hora_de_peru_y_filtros(client, auth):
    insertar(client, "blocked", fecha=datetime(2026, 11, 11, 3, 0))  # 10/11 22:00 en Perú
    insertar(client, "allowed", fecha=datetime(2026, 11, 11, 15, 0))
    serie = client.get("/dashboard/summary", headers=auth).json()["daily_series"]
    assert [d["date"] for d in serie] == ["2026-11-10", "2026-11-11"]

    def total(**filtros):
        return client.get("/events", headers=auth, params=filtros).json()["total"]

    assert total(date_from="2026-11-10", date_to="2026-11-10") == 1
    assert total(action="allowed") == 1
    assert total(branch="Tienda Piura") == 0
    assert total(pc_code="PC-LYB-01", page_size=1) == 2


def test_export_csv(client, auth):
    insertar(client, "blocked")
    client.put("/stations/1", headers=auth, json={
        "pc_code": "PC-LYB-01", "branch": "Oficinas LYB", "assigned_user": "=CMD()"})
    r = client.get("/reports/export.csv", headers=auth)
    assert r.status_code == 200 and r.content.startswith(b"\xef\xbb\xbf")
    filas = list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert len(filas) == 1 and filas[0]["assigned_user"] == "'=CMD()"
    assert filas[0]["created_at"].endswith("+00:00")


def test_crud_estaciones_y_roles(client, auth):
    nueva = {"pc_code": "pc-lyb-99", "branch": "Oficinas LYB", "assigned_user": "María Gómez"}
    r = client.post("/stations", headers=auth, json=nueva)
    assert r.status_code == 201 and r.json()["pc_code"] == "PC-LYB-99"
    assert client.post("/stations", headers=auth, json=nueva).status_code == 409
    assert client.delete(f"/stations/{r.json()['id']}", headers=auth).status_code == 204
    insertar(client, "allowed")
    assert client.delete("/stations/1", headers=auth).status_code == 409

    with client.app.state.session_factory() as db:
        db.add(AdminUser(username="aud", full_name="A", password_hash="x", role="auditor"))
        db.commit()
    auditor = {"Authorization": f"Bearer {create_token('aud', SECRETO, 5)}"}
    assert client.get("/stations", headers=auditor).status_code == 200
    assert client.post("/stations", headers=auditor, json=nueva).status_code == 403



# --- Candado código-equipo -----------------------------------------------------

EQUIPO_A = "11111111-1111-4111-8111-111111111111"
EQUIPO_B = "22222222-2222-4222-8222-222222222222"


def reclamar(client, pc, equipo):
    return client.post(f"/telemetry/stations/{pc}/claim", json={"device_id": equipo})


def estacion_por_codigo(client, auth, pc):
    return next(s for s in client.get("/stations", headers=auth).json() if s["pc_code"] == pc)


def test_un_codigo_solo_para_un_equipo(client, auth):
    r = reclamar(client, "pc-lyb-03", EQUIPO_A)
    assert r.status_code == 200 and r.json()["pc_code"] == "PC-LYB-03"
    assert reclamar(client, "PC-LYB-03", EQUIPO_A).status_code == 200  # el mismo equipo, otra vez
    r = reclamar(client, "PC-LYB-03", EQUIPO_B)
    assert r.status_code == 409 and "vinculada a otro equipo" in r.json()["detail"]
    estacion = estacion_por_codigo(client, auth, "PC-LYB-03")
    assert estacion["device_linked"] and estacion["claimed_at"]
    assert estacion["ip_address"] == "testclient"  # la IP la toma el servidor de la conexión
    assert "device_id" not in estacion  # el identificador del equipo no sale de la API
    conectadas = client.get("/stations", params={"connected": True}, headers=auth).json()
    assert "PC-LYB-03" in {s["pc_code"] for s in conectadas}  # recién configurada ya sale en el panel


def test_un_equipo_no_cambia_de_codigo_sin_que_lo_libere_el_admin(client, auth):
    assert reclamar(client, "PC-LYB-01", EQUIPO_A).status_code == 200
    r = reclamar(client, "PC-LYB-04", EQUIPO_A)  # PC-LYB-01 configurada por error como PC-LYB-04
    assert r.status_code == 409 and "ya está vinculado a PC-LYB-01" in r.json()["detail"]
    r = client.post("/predict", json={"url": "https://www.google.com", "pc_code": "PC-LYB-04", "device_id": EQUIPO_A})
    assert r.status_code == 409
    assert not estacion_por_codigo(client, auth, "PC-LYB-04")["last_seen_at"]  # nada quedó a su nombre
    client.post(f"/stations/{estacion_por_codigo(client, auth, 'PC-LYB-01')['id']}/release", headers=auth)
    assert reclamar(client, "PC-LYB-04", EQUIPO_A).status_code == 200


def test_cada_evento_guarda_el_equipo_que_lo_envio(client):
    analizar(client, "https://www.google.com", pc="PC-LYB-07", device_id=EQUIPO_A)
    analizar(client, "https://www.google.com", pc="PC-LYB-07")  # extensión 1.0, sin identificador
    with client.app.state.session_factory() as db:
        equipos = db.scalars(select(NavigationEvent.device_id).order_by(NavigationEvent.id)).all()
    assert equipos == [EQUIPO_A, None]


def test_reclamar_estacion_desactivada_o_inexistente(client, auth):
    client.put(f"/stations/{estacion_por_codigo(client, auth, 'PC-GRA-03')['id']}", headers=auth,
               json={"pc_code": "PC-GRA-03", "branch": "Tienda Grau", "is_active": False})
    assert reclamar(client, "PC-GRA-03", EQUIPO_A).status_code == 409
    assert reclamar(client, "PC-NOEXISTE", EQUIPO_A).status_code == 404
    assert reclamar(client, "PC-LYB-01", "corto").status_code == 422


def test_lista_de_estaciones_para_la_extension(client, auth):
    reclamar(client, "PC-LYB-01", EQUIPO_A)
    reclamar(client, "PC-LYB-02", EQUIPO_B)
    client.put(f"/stations/{estacion_por_codigo(client, auth, 'PC-GRA-03')['id']}", headers=auth,
               json={"pc_code": "PC-GRA-03", "branch": "Tienda Grau", "is_active": False})

    lista = client.get("/telemetry/stations", params={"device_id": EQUIPO_A}).json()
    por_codigo = {e["pc_code"]: e for e in lista}
    assert len(lista) == 20 and "PC-GRA-03" not in por_codigo  # sin las desactivadas
    assert lista[0]["pc_code"] == "PC-LYB-01" and lista[-1]["pc_code"] == "PC-GRA-02"  # orden del panel
    assert por_codigo["PC-LYB-01"] == {"pc_code": "PC-LYB-01", "branch": "Oficinas LYB",
                                       "occupied": False, "mine": True, "has_history": False}
    assert por_codigo["PC-LYB-02"]["occupied"] and not por_codigo["PC-LYB-02"]["mine"]
    assert set(lista[0]) == {"pc_code", "branch", "occupied", "mine", "has_history"}  # sin IP ni trabajador
    assert not por_codigo["PC-LYB-03"]["has_history"]
    analizar(client, "https://www.google.com", pc="PC-LYB-03")
    lista = client.get("/telemetry/stations", params={"device_id": EQUIPO_A}).json()
    assert {e["pc_code"]: e for e in lista}["PC-LYB-03"]["has_history"]  # la extensión pedirá confirmar

    sin_equipo = client.get("/telemetry/stations").json()
    assert sum(e["occupied"] for e in sin_equipo) == 2 and not any(e["mine"] for e in sin_equipo)
    assert client.get("/telemetry/stations", params={"device_id": "x"}).status_code == 422


def test_predict_respeta_el_candado(client):
    url = "https://www.google.com"
    analizar(client, url, pc="PC-LYB-05", device_id=EQUIPO_A)  # una estación libre se vincula sola
    r = client.post("/predict", json={"url": url, "pc_code": "PC-LYB-05", "device_id": EQUIPO_B})
    assert r.status_code == 409
    analizar(client, url, pc="PC-LYB-05")  # extensión antigua, sin device_id: sigue funcionando
    assert reclamar(client, "PC-LYB-05", EQUIPO_B).status_code == 409


def test_admin_libera_la_estacion(client, auth):
    reclamar(client, "PC-LYB-06", EQUIPO_A)
    estacion = estacion_por_codigo(client, auth, "PC-LYB-06")
    assert client.post(f"/stations/{estacion['id']}/release").status_code == 401
    r = client.post(f"/stations/{estacion['id']}/release", headers=auth)
    assert r.status_code == 200 and not r.json()["device_linked"] and r.json()["claimed_at"] is None
    assert reclamar(client, "PC-LYB-06", EQUIPO_B).status_code == 200


def registrar_agente(client, pc, hostname, ip=None):
    return client.post(f"/telemetry/stations/{pc}/agent", json={"hostname": hostname, "ip_address": ip})


def test_agente_registra_nombre_e_ip_reales(client, auth):
    r = registrar_agente(client, "PC-LYB-08", "DESKTOP-LYB08", "10.20.0.58")
    assert r.status_code == 200
    estacion = estacion_por_codigo(client, auth, "PC-LYB-08")
    assert (estacion["hostname"], estacion["ip_address"], estacion["agent_linked"]) == \
        ("DESKTOP-LYB08", "10.20.0.58", True)
    assert registrar_agente(client, "PC-LYB-08", "desktop-lyb08", "10.20.0.77").status_code == 200  # otra IP
    assert estacion_por_codigo(client, auth, "PC-LYB-08")["ip_address"] == "10.20.0.77"
    assert registrar_agente(client, "PC-LYB-09", "DESKTOP-X", "127.0.0.1").status_code == 200
    assert estacion_por_codigo(client, auth, "PC-LYB-09")["ip_address"] == "testclient"  # loopback no sirve
    assert registrar_agente(client, "PC-LYB-08", "mal nombre!").status_code == 422


def test_agente_no_mezcla_dos_pcs(client, auth):
    registrar_agente(client, "PC-LYB-03", "DESKTOP-TRES")
    r = registrar_agente(client, "PC-LYB-03", "DESKTOP-UNO")  # otra PC con el mismo código
    assert r.status_code == 409 and "registrada para el equipo DESKTOP-TRES" in r.json()["detail"]
    r = registrar_agente(client, "PC-LYB-01", "DESKTOP-TRES")  # la PC 3 configurada como PC 1
    assert r.status_code == 409 and "ya está registrado como PC-LYB-03" in r.json()["detail"]
    assert estacion_por_codigo(client, auth, "PC-LYB-01")["hostname"] is None
    client.post(f"/stations/{estacion_por_codigo(client, auth, 'PC-LYB-03')['id']}/release", headers=auth)
    assert not estacion_por_codigo(client, auth, "PC-LYB-03")["agent_linked"]
    assert registrar_agente(client, "PC-LYB-03", "DESKTOP-UNO").status_code == 200


def test_ip_del_router_no_se_guarda(tmp_path):
    from api.binding import router_ips

    tabla = tmp_path / "route"
    tabla.write_text("Iface\tDestination\tGateway\tFlags\n"
                     "eth0\t00000000\t0164A8C0\t0003\n"     # predeterminada vía 192.168.100.1
                     "eth0\t0064A8C0\t00000000\t0001\n")    # red local, sin puerta de enlace
    assert router_ips("10.0.0.1, ", tabla) == {"192.168.100.1", "10.0.0.1"}
    assert router_ips("", tmp_path / "no-existe") == frozenset()

    ajustes = Settings(db_path=tmp_path / "r.db", admin_password=CLAVE, jwt_secret=SECRETO)
    with TestClient(create_app(ajustes)) as c:
        analizar(c, "https://www.google.com", pc="PC-LYB-02")
    ajustes.router_ips = "testclient"  # el servidor de pruebas ve a todos como "testclient"
    with TestClient(create_app(ajustes)) as c:
        with c.app.state.session_factory() as db:  # al arrancar se borró la IP falsa
            assert db.scalar(select(Station.ip_address).where(Station.pc_code == "PC-LYB-02")) is None
        analizar(c, "https://www.google.com", pc="PC-LYB-02", device_id=EQUIPO_A)
        assert reclamar(c, "PC-LYB-02", EQUIPO_A).status_code == 200
        with c.app.state.session_factory() as db:
            assert db.scalar(select(Station.ip_address).where(Station.pc_code == "PC-LYB-02")) is None


def test_migracion_agrega_columnas_a_una_base_antigua(settings):
    import sqlite3

    with TestClient(create_app(settings)):
        pass
    with sqlite3.connect(settings.db_path) as conexion:  # simula la base de la versión anterior
        conexion.execute("ALTER TABLE stations DROP COLUMN device_id")
        conexion.execute("ALTER TABLE stations DROP COLUMN claimed_at")
        conexion.execute("ALTER TABLE stations DROP COLUMN agent_hostname")
        conexion.execute("DROP INDEX ix_navigation_events_device_id")
        conexion.execute("ALTER TABLE navigation_events DROP COLUMN device_id")
    with TestClient(create_app(settings)) as c:
        with c.app.state.session_factory() as db:
            columnas = {fila[1] for fila in db.execute(text("PRAGMA table_info(stations)"))}
            assert {"device_id", "claimed_at", "agent_hostname"} <= columnas
            eventos = {fila[1] for fila in db.execute(text("PRAGMA table_info(navigation_events)"))}
            assert "device_id" in eventos
            assert db.execute(text("SELECT COUNT(*) FROM stations")).scalar() == 21
        assert reclamar(c, "PC-LYB-01", EQUIPO_A).status_code == 200

# --- CORS --------------------------------------------------------------------

@pytest.mark.parametrize("origen, permitido", [
    ("http://localhost:5173", True),
    ("http://127.0.0.1:5173", True),
    ("http://192.168.1.50:5173", True),
    ("http://10.0.0.5:5173", True),
    ("http://172.16.0.2:5173", True),
    ("http://172.31.255.254:5173", True),
    ("http://172.32.0.1:5173", False),
    ("http://172.15.0.1:5173", False),
    ("http://8.8.8.8:5173", False),
    ("http://192.168.1.50.evil.com", False),
    ("http://10.evil.com", False),
])
def test_cors_solo_red_local(client, origen, permitido):
    r = client.get("/health", headers={"Origin": origen})
    assert (r.headers.get("access-control-allow-origin") == origen) is permitido



# --- Medición programada ------------------------------------------------------

def programar(client, auth, minutos_hasta=30, basal=30, operacion=60):
    inicio = (datetime.now(timezone.utc) + timedelta(minutes=minutos_hasta)).isoformat()
    return client.post("/measurements", headers=auth,
                       json={"start_at": inicio, "basal_minutes": basal, "operacion_minutes": operacion})


def test_programar_valida_anticipacion_cruces_y_permisos(client, auth, settings):
    assert programar(client, auth, minutos_hasta=5).status_code == 422  # menos de 10 min
    assert programar(client, auth, minutos_hasta=60 * 24 * 40).status_code == 422
    r = programar(client, auth)
    assert r.status_code == 201
    run = r.json()
    assert (run["status"], run["basal_minutes"], run["operacion_minutes"], run["created_by"]) == \
        ("programada", 30, 60, "admin")
    assert programar(client, auth, minutos_hasta=60).status_code == 409  # se cruza con la anterior
    assert programar(client, auth, minutos_hasta=130).status_code == 201  # después de que termine
    assert programar(client, auth, basal=0).status_code == 422
    assert client.post("/measurements", json={}).status_code == 401
    with client.app.state.session_factory() as db:
        db.add(AdminUser(username="aud", full_name="Auditor", role="auditor", password_hash="x"))
        db.commit()
    lectura = {"Authorization": f"Bearer {create_token('aud', SECRETO, 5)}"}
    assert programar(client, lectura, minutos_hasta=400).status_code == 403
    assert client.get("/measurements", headers=lectura).status_code == 200

    assert client.post(f"/measurements/{run['id']}/cancel", headers=auth).json()["status"] == "cancelada"
    assert client.post(f"/measurements/{run['id']}/cancel", headers=auth).status_code == 409
    assert programar(client, auth, minutos_hasta=35).status_code == 201  # el hueco quedó libre


def test_extension_y_agentes_leen_la_programacion(client, auth):
    sin = client.get("/telemetry/schedule").json()
    assert sin["run"] is None and sin["server_time"].endswith("+00:00")
    run = programar(client, auth).json()

    reclamar(client, "PC-LYB-02", EQUIPO_A)
    reclamar(client, "PC-LYB-01", EQUIPO_B)  # vinculada, pero su extensión aún no leyó la programación
    r = client.get("/telemetry/schedule", params={"device_id": EQUIPO_A, "version": "1.3.0"})
    assert r.json()["run"]["id"] == run["id"] and r.json()["run"]["basal_end"]
    assert client.get("/telemetry/schedule", params={"version": "x<1"}).status_code == 422
    client.get("/telemetry/schedule", params={"agent": "server"})
    registrar_agente(client, "PC-LYB-02", "DESKTOP-DOS", "10.0.0.2")

    estado = client.get(f"/measurements/{run['id']}/status", headers=auth).json()
    fila = next(e for e in estado["stations"] if e["pc_code"] == "PC-LYB-02")
    assert (fila["extension_version"], fila["schedule_received"], fila["agent_ready"]) == ("1.3.0", True, True)
    assert estado["server"]["agent_ready"]
    otra = next(e for e in estado["stations"] if e["pc_code"] == "PC-LYB-01")
    assert not otra["schedule_received"] and not otra["agent_ready"]


def test_estado_cuenta_muestras_y_detecta_navegacion_en_la_basal(client, auth):
    run = programar(client, auth).json()
    inicio = datetime.fromisoformat(run["start_at"])
    with client.app.state.session_factory() as db:
        db.execute(text("UPDATE measurement_runs SET start_at = :t"),
                    {"t": (datetime.now(timezone.utc) - timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S.%f")})
        db.commit()
    assert inicio  # la fecha de la API trae zona horaria
    assert client.get("/measurements", headers=auth).json()[0]["status"] == "basal"
    analizar(client, "https://www.google.com", pc="PC-PIU-01")  # PhishGuard no estaba en pausa
    client.post("/telemetry/hardware", json={"source_type": "endpoint", "phase": "basal",
                                              "pc_code": "PC-PIU-01", "cpu_pct": 0.1, "ram_mb": 0})
    estado = client.get(f"/measurements/{run['id']}/status", headers=auth).json()
    fila = next(e for e in estado["stations"] if e["pc_code"] == "PC-PIU-01")
    assert (fila["events_in_basal"], fila["basal_samples"], fila["operacion_samples"]) == (1, 1, 0)


# --- Equipos en vivo y pausa desde el panel ----------------------------------------------------

def equipo(client, auth, station_id):
    return next(e for e in client.get("/devices", headers=auth).json() if e["id"] == station_id)


def test_equipos_muestra_estado_y_la_pausa_remota_llega_a_la_extension(client, auth):
    reclamar(client, "PC-LYB-02", EQUIPO_A)
    senal = {"device_id": EQUIPO_A, "version": "1.3.0", "state": "activa"}
    assert client.get("/telemetry/schedule", params=senal).json()["paused"] is False
    registrar_agente(client, "PC-LYB-02", "DESKTOP-DOS", "10.0.0.2")

    equipos = {e["pc_code"]: e for e in client.get("/devices", headers=auth).json()}
    dos = equipos["PC-LYB-02"]
    assert (dos["pc"], dos["extension"], dos["extension_version"], dos["has_agent"]) == \
        ("encendida", "activa", "1.3.0", True)
    assert equipos["PC-LYB-01"]["extension"] == "no_instalada"
    assert equipos["PC-LYB-01"]["pc"] == "sin_senal"

    # Solo el administrador pausa; queda quién y cuándo.
    sid = dos["id"]
    with client.app.state.session_factory() as db:
        db.add(AdminUser(username="aud", full_name="A", password_hash="x", role="auditor"))
        db.commit()
    lector = {"Authorization": f"Bearer {create_token('aud', SECRETO, 5)}"}
    assert client.post(f"/devices/{sid}/pause", json={"paused": True}, headers=lector).status_code == 403
    assert client.get("/devices", headers=lector).status_code == 200  # el auditor sí puede ver
    r = client.post(f"/devices/{sid}/pause", json={"paused": True}, headers=auth).json()
    assert (r["remote_paused"], r["remote_paused_by"], r["extension"]) == (True, "admin", "pausa_pendiente")

    # La extensión recibe la orden y confirma su nuevo estado en la siguiente consulta.
    assert client.get("/telemetry/schedule", params=senal).json()["paused"] is True
    client.get("/telemetry/schedule", params={**senal, "state": "pausada"})
    assert equipo(client, auth, sid)["extension"] == "pausada"
    assert client.get("/telemetry/schedule", params={"device_id": EQUIPO_B}).json()["paused"] is False

    client.post(f"/devices/{sid}/pause", json={"paused": False}, headers=auth)
    assert equipo(client, auth, sid)["extension"] == "reanudacion_pendiente"
    assert client.get("/telemetry/schedule", params={**senal, "state": "pausada"}).json()["paused"] is False
    client.get("/telemetry/schedule", params=senal)
    assert equipo(client, auth, sid)["extension"] == "activa"


def test_equipos_sin_senal_y_en_pausa_por_medicion(client, auth):
    reclamar(client, "PC-LYB-02", EQUIPO_A)
    client.get("/telemetry/schedule", params={"device_id": EQUIPO_A, "version": "1.3.0", "state": "activa"})
    with client.app.state.session_factory() as db:  # última señal hace 10 minutos
        db.execute(text("UPDATE stations SET schedule_seen_at = :t, last_seen_at = NULL WHERE pc_code = 'PC-LYB-02'"),
                   {"t": (datetime.now(timezone.utc) - timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S.%f")})
        db.commit()
    fila = next(e for e in client.get("/devices", headers=auth).json() if e["pc_code"] == "PC-LYB-02")
    assert (fila["pc"], fila["extension"]) == ("sin_senal", "sin_senal")

    # Si ya leyó una medición que está en su basal, se muestra en pausa por medición, no sin señal.
    run = programar(client, auth).json()
    client.get("/telemetry/schedule", params={"device_id": EQUIPO_A, "version": "1.3.0", "state": "activa"})
    with client.app.state.session_factory() as db:
        hace = lambda m: (datetime.now(timezone.utc) - timedelta(minutes=m)).strftime("%Y-%m-%d %H:%M:%S.%f")  # noqa: E731
        db.execute(text("UPDATE measurement_runs SET start_at = :s, created_at = :c WHERE id = :i"),
                   {"s": hace(5), "c": hace(60), "i": run["id"]})
        db.execute(text("UPDATE stations SET schedule_seen_at = :t WHERE pc_code = 'PC-LYB-02'"), {"t": hace(8)})
        db.commit()
    fila = next(e for e in client.get("/devices", headers=auth).json() if e["pc_code"] == "PC-LYB-02")
    assert fila["extension"] == "medicion"


def test_prueba_con_una_sola_pc_y_borrarla(client, auth):
    reclamar(client, "PC-LYB-02", EQUIPO_A)
    reclamar(client, "PC-LYB-01", EQUIPO_B)
    inicio = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
    malo = client.post("/measurements", headers=auth, json={"start_at": inicio, "stations": ["PC-NOEXISTE"]})
    assert malo.status_code == 422 and "PC-NOEXISTE" in malo.json()["detail"]
    run = client.post("/measurements", headers=auth, json={
        "start_at": inicio, "basal_minutes": 5, "operacion_minutes": 5, "stations": ["pc-lyb-02"]}).json()
    assert run["stations"] == ["PC-LYB-02"]

    # Solo la extensión elegida recibe la medición (y se pausa); los agentes la reciben siempre.
    leer = lambda equipo: client.get("/telemetry/schedule", params={"device_id": equipo}).json()["run"]  # noqa: E731
    assert leer(EQUIPO_A)["id"] == run["id"] and leer(EQUIPO_B) is None
    assert client.get("/telemetry/schedule").json()["run"]["id"] == run["id"]
    filas = client.get(f"/measurements/{run['id']}/status", headers=auth).json()["stations"]
    assert [f["pc_code"] for f in filas] == ["PC-LYB-02"]

    # Ya en la basal: las muestras de otras PC no cuentan; las de la elegida y el servidor sí.
    with client.app.state.session_factory() as db:
        db.execute(text("UPDATE measurement_runs SET start_at = :t"),
                   {"t": (datetime.now(timezone.utc) - timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M:%S.%f")})
        db.commit()
    muestra = lambda pc, tipo="endpoint": {"source_type": tipo, "phase": "basal", "pc_code": pc,  # noqa: E731
                                           "cpu_pct": 0, "ram_mb": 0}
    r = client.post("/telemetry/hardware", json=[muestra("PC-LYB-01"), muestra("PC-LYB-02"), muestra(None, "server")])
    assert r.json()["inserted"] == 2
    assert client.delete(f"/measurements/{run['id']}", headers=auth).status_code == 409  # sigue activa

    assert client.post(f"/measurements/{run['id']}/cancel", headers=auth).status_code == 200
    assert client.delete(f"/measurements/{run['id']}", headers=auth).json() == {"deleted_samples": 2}
    assert client.get("/measurements", headers=auth).json() == []
    with client.app.state.session_factory() as db:
        assert db.execute(text("SELECT count(*) FROM hardware_metrics")).scalar() == 0


def test_resultados_y_exportacion_de_una_medicion(client, auth):
    reclamar(client, "PC-LYB-02", EQUIPO_A)
    run = programar(client, auth).json()
    ahora = datetime.now(timezone.utc)
    with client.app.state.session_factory() as db:  # ya en operación: basal de hace 40 a 10 minutos
        db.execute(text("UPDATE measurement_runs SET start_at = :t"),
                   {"t": (ahora - timedelta(minutes=40)).strftime("%Y-%m-%d %H:%M:%S.%f")})
        db.commit()
    hace = lambda m: (ahora - timedelta(minutes=m)).isoformat()  # noqa: E731
    lote = [
        {"source_type": "endpoint", "pc_code": "PC-LYB-02", "phase": "basal", "cpu_pct": 0, "ram_mb": 2, "recorded_at": hace(20)},
        {"source_type": "endpoint", "pc_code": "PC-LYB-02", "phase": "basal", "cpu_pct": 0, "ram_mb": 4, "recorded_at": hace(19)},
        {"source_type": "endpoint", "pc_code": "PC-LYB-02", "phase": "operacion", "cpu_pct": 0.5, "ram_mb": 73, "recorded_at": hace(5)},
        {"source_type": "server", "phase": "basal", "cpu_pct": 1, "ram_mb": 200, "recorded_at": hace(20)},
        {"source_type": "server", "phase": "operacion", "cpu_pct": 2, "ram_mb": 210, "recorded_at": hace(5)},
        {"source_type": "server", "phase": "operacion", "cpu_pct": 9, "ram_mb": 999, "recorded_at": hace(60)},  # fuera
    ]
    assert client.post("/telemetry/hardware", json=lote).json()["inserted"] == 6

    estado = client.get(f"/measurements/{run['id']}/status", headers=auth).json()
    servidor, pc = estado["results"]
    assert servidor["pc_code"] is None and estado["server_result_valid"]
    assert (servidor["basal_samples"], servidor["operacion_samples"], servidor["delta_cpu"]) == (1, 1, 1)
    assert pc["pc_code"] == "PC-LYB-02" and pc["ram_basal"] == 3 and pc["delta_ram"] == 70
    assert pc["cpu_ok"] and pc["ram_ok"]

    resumen = client.get(f"/measurements/{run['id']}/export.csv", headers=auth)
    lineas = resumen.content.decode("utf-8-sig").splitlines()
    assert lineas[0].startswith("medicion,inicio_basal_utc") and len(lineas) == 3
    assert lineas[2].split(",")[5:8] == ["PC-LYB-02", "2", "1"] and lineas[2].endswith(",70.0,si,si")
    muestras = client.get(f"/measurements/{run['id']}/export.csv", params={"tipo": "muestras"}, headers=auth)
    assert len(muestras.text.splitlines()) == 1 + 5  # encabezado + las 5 del horario
    assert client.get(f"/measurements/{run['id']}/export.csv").status_code == 401
