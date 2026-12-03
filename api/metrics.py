"""Cálculo de los indicadores de la tesis (funciones puras)."""

import numpy as np


def kpis(eventos: list) -> dict:
    """IP, TIW y TIP del postest.

    IP  = incidentes: URL fraudulentas que SÍ se cargaron (falsos negativos confirmados).
    TIW = enlaces bloqueados preventivamente + IP.
    TIP = IP / TIW * 100 (0.0 si TIW == 0).

    Aparte se informa cuántos bloqueos resultaron falsos positivos en auditoría y el
    TIP que se obtendría excluyéndolos de TIW (no reemplaza a la definición oficial).
    """
    bloqueados = sum(e.action_taken == "blocked" for e in eventos)
    ip = sum(e.audit_status == "confirmed_fn" for e in eventos)
    fp = sum(e.audit_status == "confirmed_fp" for e in eventos)
    tiw = bloqueados + ip
    tiw_sin_fp = tiw - fp
    return {
        "total_urls": len(eventos),
        "blocked_count": bloqueados,
        "ip_count": ip,
        "tiw_count": tiw,
        "tip_pct": ip / tiw * 100 if tiw else 0.0,
        "confirmed_fp_count": fp,
        "tip_pct_excluding_fp": ip / tiw_sin_fp * 100 if tiw_sin_fp else 0.0,
        "whitelisted_count": sum(e.action_taken == "whitelisted" for e in eventos),
        "pending_audit_count": sum(e.audit_status == "pending" for e in eventos),
        "avg_t_inf_ms": promedio([e.t_inf_ms for e in eventos]),
        "avg_t_total_ms": promedio([e.t_total_ms for e in eventos]),
    }


def promedio(valores: list) -> float | None:
    validos = [v for v in valores if v is not None]
    return float(np.mean(validos)) if validos else None


def latency_stats(valores: list, umbral: float) -> dict:
    """Promedio, p95 (interpolación lineal) y cumplimiento estricto (< umbral)."""
    validos = np.array([v for v in valores if v is not None], dtype=float)
    if validos.size == 0:
        return {"n": 0, "avg_ms": None, "p95_ms": None, "max_ms": None, "threshold_ms": umbral,
                "pct_under_threshold": None, "avg_ok": None, "p95_ok": None}
    media, p95 = float(validos.mean()), float(np.percentile(validos, 95))
    return {"n": int(validos.size), "avg_ms": media, "p95_ms": p95, "max_ms": float(validos.max()),
            "threshold_ms": umbral, "pct_under_threshold": float((validos < umbral).mean() * 100),
            "avg_ok": media < umbral, "p95_ok": p95 < umbral}


def resource_delta(muestras: list, atributo: str, umbral: float) -> dict:
    """Delta = promedio en operación - promedio basal. None si falta alguna fase."""
    basal = [getattr(m, atributo) for m in muestras if m.phase == "basal"]
    operacion = [getattr(m, atributo) for m in muestras if m.phase == "operacion"]
    delta = promedio(operacion) - promedio(basal) if basal and operacion else None
    return {
        "n_basal": len(basal), "n_operacion": len(operacion),
        "avg_basal": promedio(basal), "avg_operacion": promedio(operacion),
        "p95_operacion": float(np.percentile(operacion, 95)) if operacion else None,
        "delta": delta, "threshold": umbral,
        "ok": delta < umbral if delta is not None else None,
    }
