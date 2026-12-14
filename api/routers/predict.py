from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.binding import bind, client_ip, conflict
from api.deps import get_db, get_station
from api.ml_service import browser_host, is_whitelisted
from api.models import NavigationEvent, WhitelistDomain, utcnow
from api.schemas import PredictIn, PredictOut
from features import URLInvalidaError

router = APIRouter(tags=["inferencia"])


@router.post("/predict", response_model=PredictOut)
def predict(datos: PredictIn, request: Request, db: Session = Depends(get_db)):
    ml = request.app.state.ml
    estacion = get_station(db, datos.pc_code)
    # Sin device_id (extensión antigua) no hay candado; con él, un código no se comparte.
    if datos.device_id and not bind(db, estacion, datos.device_id):
        raise conflict(estacion)
    dominios = set(db.scalars(select(WhitelistDomain.domain)))

    try:
        host = browser_host(datos.url)
        if is_whitelisted(host, dominios):
            prediccion, probabilidad, t_inf, accion = 0, None, None, "whitelisted"
        else:
            prediccion, probabilidad, t_inf = ml.predict(datos.url)
            accion = "blocked" if prediccion == 1 else "allowed"
    except URLInvalidaError as error:
        raise HTTPException(422, str(error)) from error

    estacion.last_seen_at = utcnow()
    estacion.ip_address = datos.ip_address or client_ip(request) or estacion.ip_address
    evento = NavigationEvent(
        station_id=estacion.id, url=datos.url, domain=host, prediction=prediccion,
        probability=probabilidad, action_taken=accion, model_version=ml.model_version,
        t_ext_ms=datos.t_ext_ms, t_inf_ms=t_inf,
    )
    db.add(evento)
    db.commit()
    return PredictOut(event_id=evento.id, prediction=prediccion, probability=probabilidad,
                      action=accion, t_inf_ms=t_inf, t_ext_ms=datos.t_ext_ms)
