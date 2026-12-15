"""Pruebas de los scripts de analysis/."""

import sys
from pathlib import Path

import httpx
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "analysis"))

import monitor_agent
import retrospective_audit as audit
import statistical_tests as st


def test_auditoria_clasifica_por_url_exacta():
    lista = {audit.normalize("HTTP://Malo.test/login#x")}
    assert audit.classify("http://malo.test/login", lista, None) == ("confirmed_fn", "PhishTank")
    estado, fuente = audit.classify("http://malo.test/otra", lista, set())
    assert estado == "verified_ok" and "Safe Browsing" in fuente and "PhishTank" in fuente


def test_safe_browsing_en_lotes_sin_clave_en_la_url():
    pedidos = []

    def responder(peticion):
        pedidos.append(peticion)
        return httpx.Response(200, json={"matches": [{"threat": {"url": "http://u0"}}]}
                              if len(pedidos) == 1 else {})

    with httpx.Client(transport=httpx.MockTransport(responder)) as c:
        assert audit.check_safe_browsing([f"http://u{i}" for i in range(501)], "K", c) == {"http://u0"}
    assert len(pedidos) == 2 and "K" not in str(pedidos[0].url)


def test_prueba_pareada_elige_segun_normalidad():
    antes = np.array([20, 22, 25, 19, 30, 28, 24, 26.0])
    r = st.paired_test(antes, antes - np.array([9, 10, 11, 10.5, 9.5, 10.2, 9.8, 10.1]))
    assert r["test"] == "t de Student pareada" and r["p"] < 0.05
    r = st.paired_test(antes, antes - np.array([1, 1.1, 1.2, 1, 1.1, 1.2, 1, 40]))
    assert r["test"].endswith("Wilcoxon") and r["effect"] == 1
    assert st.paired_test(antes, antes)["test"] is None
    with pytest.raises(ValueError):
        st.paired_test([1, 2], [0, 0])


def test_postest_usa_la_definicion_de_la_api(tmp_path):
    ruta = tmp_path / "o2.csv"
    ruta.write_text("pc_code,action_taken,audit_status\n"
                    "PC-A,blocked,pending\nPC-A,allowed,confirmed_fn\nPC-A,allowed,pending\n",
                    encoding="utf-8-sig")
    tabla, pendientes = st.load_postest(ruta, "pc_code")
    assert tabla.loc["PC-A"].tolist() == [1, 2, 50.0] and pendientes == 1


def test_agente_no_registra_ceros_sin_procesos():
    assert monitor_agent.Sampler(lambda: []).sample() is None
    import psutil
    cpu, ram = monitor_agent.Sampler(lambda: [psutil.Process()]).sample()
    assert 0 <= cpu <= 100 and ram > 0


def test_agente_se_presenta_y_no_mide_con_el_codigo_de_otra_pc(tmp_path, monkeypatch, capsys):
    from fastapi.testclient import TestClient

    from api.config import Settings
    from api.main import create_app

    ajustes = Settings(db_path=tmp_path / "a.db", admin_password="Clave-de-prueba-1", jwt_secret="s" * 32)
    with TestClient(create_app(ajustes)) as c:
        monkeypatch.setattr(monitor_agent.socket, "gethostname", lambda: "PC TRES")
        monitor_agent.register(c, "http://testserver", "PC-LYB-03")
        assert "PC-TRES" in capsys.readouterr().out  # el espacio no es válido en un nombre de equipo

        monkeypatch.setattr(monitor_agent.socket, "gethostname", lambda: "PC-UNO")
        assert "registrada para el equipo PC-TRES" in monitor_agent.register(c, "http://testserver", "PC-LYB-03")
        assert "no está registrada" in monitor_agent.register(c, "http://testserver", "PC-NOEXISTE")
        # La medición manual no arranca con un código ajeno.
        monkeypatch.setattr(monitor_agent, "DATA_DIR", tmp_path)
        monkeypatch.setattr(monitor_agent, "Sender", lambda *a: type("S", (), {"client": c, "queue": []})())
        with pytest.raises(SystemExit, match="registrada para el equipo PC-TRES"):
            monitor_agent.run(monitor_agent.argparse.Namespace(
                mode="endpoint", pc_code="PC-LYB-03", api_url="http://testserver", reenviar_pendientes=False))

        # El agente programado lee la próxima medición y la diferencia de reloj con el servidor.
        offset, corrida = monitor_agent.fetch_schedule(c, "http://testserver", server=True)
        assert corrida is None and abs(offset.total_seconds()) < 5
        assert c.app.state.server_agent_seen_at is not None

    nombre, ip = monitor_agent.identity("http://127.0.0.1:8000")
    assert nombre and ip is None  # la IP de loopback no identifica a la PC


def test_medicion_sigue_las_fases_y_se_detiene_si_la_cancelan(tmp_path, monkeypatch):
    monkeypatch.setattr(monitor_agent, "SAMPLE_S", 0.001)
    monkeypatch.setattr(monitor_agent, "POLL_S", 0)
    fases = iter(["espera", "espera", "basal", "basal", "operacion", "operacion", "operacion"])
    enviadas, avisos, minutos = [], [], iter([True] * 6 + [False])

    class Envio:
        queue = enviadas
        def flush(self):
            pass

    import psutil
    monitor_agent.measure(Envio(), monitor_agent.Sampler(lambda: [psutil.Process()]), tmp_path / "m.csv",
                          lambda: next(fases), avisos.append, mode="endpoint", pc_code="PC-LYB-01",
                          every_minute=lambda: next(minutos), progress=False)
    assert avisos == ["basal", "operacion"]
    assert [m["phase"] for m in enviadas] == ["basal", "basal", "operacion", "operacion"]  # la espera no se mide
    assert (tmp_path / "m.csv").read_text().count("\n") == 5  # encabezado + 4; la 7.ª vuelta se cancela
