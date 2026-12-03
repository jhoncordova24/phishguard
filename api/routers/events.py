import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.deps import current_user, event_query, get_db
from api.models import NavigationEvent
from api.schemas import AuditIn, EventOut, EventPage

router = APIRouter(tags=["eventos y reportes"], dependencies=[Depends(current_user)])


@router.get("/events", response_model=EventPage)
def listar(consulta=Depends(event_query), page: int = Query(1, ge=1),
           page_size: int = Query(50, ge=1, le=500), db: Session = Depends(get_db)):
    total = db.scalar(select(func.count()).select_from(consulta.subquery()))
    ordenada = consulta.order_by(NavigationEvent.created_at.desc(), NavigationEvent.id.desc())
    items = db.scalars(ordenada.offset((page - 1) * page_size).limit(page_size))
    return EventPage(total=total, page=page, page_size=page_size,
                     items=[EventOut.from_event(e) for e in items])


@router.patch("/events/{event_id}/audit", response_model=EventOut)
def auditar(event_id: int, datos: AuditIn, db: Session = Depends(get_db)):
    evento = db.get(NavigationEvent, event_id)
    if evento is None:
        raise HTTPException(404, "Evento no encontrado")
    # Un falso negativo solo puede ser una URL que se cargó; un falso positivo, una bloqueada.
    if datos.audit_status == "confirmed_fn" and evento.action_taken == "blocked":
        raise HTTPException(422, "Un evento bloqueado no puede ser falso negativo")
    if datos.audit_status == "confirmed_fp" and evento.action_taken != "blocked":
        raise HTTPException(422, "Solo un evento bloqueado puede ser falso positivo")
    evento.audit_status, evento.audit_source = datos.audit_status, datos.audit_source
    db.commit()
    return EventOut.from_event(evento)


def _celda(valor):
    """Evita que Excel interprete como fórmula un texto que venga de fuera."""
    if isinstance(valor, str) and valor.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + valor
    return valor


@router.get("/reports/export.csv")
def exportar(consulta=Depends(event_query), db: Session = Depends(get_db)):
    columnas = list(EventOut.model_fields)
    salida = io.StringIO()
    escritor = csv.writer(salida)
    escritor.writerow(columnas)
    for evento in db.scalars(consulta.order_by(NavigationEvent.created_at, NavigationEvent.id)):
        fila = EventOut.from_event(evento).model_dump()  # created_at sale en UTC (ISO 8601)
        escritor.writerow([_celda(fila[c]) for c in columnas])
    return Response(
        salida.getvalue().encode("utf-8-sig"),  # BOM: Excel reconoce las tildes
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="phishguard_eventos.csv"'})
