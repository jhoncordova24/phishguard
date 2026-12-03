from fastapi import APIRouter, Request

router = APIRouter(tags=["sistema"])


@router.get("/health")
def health(request: Request):
    ml = request.app.state.ml
    return {"status": "ok", "model_loaded": True, "model_version": ml.model_version,
            "sha256_verified": True}


@router.get("/model-info")
def model_info(request: Request):
    ml = request.app.state.ml
    return {"model_version": ml.model_version, "sha256": ml.sha256, "sha256_verified": True,
            "metrics": ml.model_card["metricas_test"], "model_card": ml.model_card}
