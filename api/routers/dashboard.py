from collections import defaultdict
from datetime import timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from api import config
from api.deps import apply_range, current_user, date_range, get_db
from api.metrics import kpis, latency_stats, resource_delta
from api.models import BRANCHES, HardwareMetric, NavigationEvent, Station, estacion_operativa
from api.schemas import EventOut

router = APIRouter(prefix="/dashboard", tags=["dashboard"], dependencies=[Depends(current_user)])


def _eventos(db: Session, rango) -> list[NavigationEvent]:
    consulta = select(NavigationEvent).order_by(NavigationEvent.created_at, NavigationEvent.id)
    return list(db.scalars(apply_range(consulta, NavigationEvent.created_at, rango)))


@router.get("/summary")
def summary(rango=Depends(date_range), db: Session = Depends(get_db)):
    eventos = _eventos(db, rango)
    por_dia = defaultdict(list)
    for e in eventos:
        dia = e.created_at.replace(tzinfo=timezone.utc).astimezone(config.LOCAL_TZ).date()
        por_dia[dia.isoformat()].append(e)
    bloqueados = [e for e in eventos if e.action_taken == "blocked"]
    return {
        "global": kpis(eventos),
        "by_branch": {s: kpis([e for e in eventos if e.station.branch == s]) for s in BRANCHES},
        "daily_series": [{"date": d, **kpis(lista)} for d, lista in sorted(por_dia.items())],
        "recent_alerts": [EventOut.from_event(e) for e in reversed(bloqueados[-10:])],
    }


def _latencias(eventos: list) -> dict:
    return {
        "t_inf": latency_stats([e.t_inf_ms for e in eventos], config.UMBRAL_T_INF_MS),
        "t_total": latency_stats([e.t_total_ms for e in eventos], config.UMBRAL_T_TOTAL_MS),
    }


def _recursos(muestras: list) -> dict:
    return {
        "delta_cpu_pct": resource_delta(muestras, "cpu_pct", config.UMBRAL_DELTA_CPU_PCT),
        "delta_ram_mb": resource_delta(muestras, "ram_mb", config.UMBRAL_DELTA_RAM_MB),
    }


@router.get("/oe2-performance")
def oe2_performance(rango=Depends(date_range), db: Session = Depends(get_db)):
    eventos = _eventos(db, rango)
    muestras = list(db.scalars(
        apply_range(select(HardwareMetric), HardwareMetric.recorded_at, rango)))
    # Solo máquinas que alguna vez se conectaron; no depende del rango de fechas.
    estaciones = list(db.scalars(
        select(Station).where(estacion_operativa()).order_by(Station.pc_code)))
    return {
        "total_stations": len(estaciones),
        "global_latency": _latencias(eventos),
        "stations": [{
            "pc_code": s.pc_code, "assigned_user": s.assigned_user, "branch": s.branch,
            **_latencias([e for e in eventos if e.station_id == s.id]),
            **_recursos([m for m in muestras
                         if m.station_id == s.id and m.source_type == "endpoint"]),
        } for s in estaciones],
        "server": _recursos([m for m in muestras if m.source_type == "server"]),
    }
