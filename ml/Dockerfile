FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DELTRIX_ARTIFACT_DIR=/app/ml/artifacts/v3 \
    MPLBACKEND=Agg \
    MPLCONFIGDIR=/tmp/matplotlib

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt /app/ml/requirements.txt
RUN pip install --no-cache-dir -r /app/ml/requirements.txt

RUN groupadd --system app && useradd --system --gid app --home-dir /app app

COPY . /app/ml/

USER app

EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=5s --start-period=20s --retries=12 \
    CMD python -c "import json, urllib.request; d = json.load(urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)); assert d.get('status') == 'ok' and d.get('modelLoaded') is True"

CMD ["python", "-m", "uvicorn", "ml.scoring_service:app", "--host", "0.0.0.0", "--port", "8000"]
