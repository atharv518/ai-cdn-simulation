FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
ENV OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
COPY requirements-base.txt requirements-ai.txt requirements-orchestrator.txt ./
RUN pip install --no-cache-dir -r requirements-orchestrator.txt
COPY modules/ modules/
COPY ai/artifacts/ ai/artifacts/
COPY services/orchestrator/app.py services/orchestrator/app.py
USER 10001:10001
CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT:?PORT is required} --workers 1 --threads 8 --timeout 60 'services.orchestrator.app:create_app()'"]
