FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements-base.txt ./
RUN pip install --no-cache-dir -r requirements-base.txt
ARG ENABLE_GCS=false
RUN if [ "$ENABLE_GCS" = true ]; then pip install --no-cache-dir "google-cloud-storage>=3,<4"; fi
COPY modules/ modules/
COPY services/origin/app.py services/origin/app.py
USER 10001:10001
CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT:?PORT is required} --workers 1 --threads 8 --timeout 60 'services.origin.app:create_app()'"]
