# API de PhishGuard. Python 3.12 (no 3.11): es la versión con la que se entrenó y validó el
# modelo, y numpy 2.5.5 (fijada en requirements.txt) no se publica para 3.11.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

# libgomp1: lo necesita XGBoost.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
COPY api/requirements.txt ./api/requirements.txt
RUN pip install -c requirements.txt -r api/requirements.txt

COPY features.py ./
COPY api/ ./api/
COPY ml/ ./ml/

EXPOSE 8000
# La API verifica el SHA-256 del modelo contra ml/models/model_card.json al arrancar.
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
