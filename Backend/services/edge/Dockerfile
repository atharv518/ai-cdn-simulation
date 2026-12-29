FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements-base.txt ./
RUN pip install --no-cache-dir -r requirements-base.txt
COPY modules/ modules/
COPY services/edge/app.py services/edge/app.py
USER 10001:10001
CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT:?PORT is required} --workers 1 --threads 8 --timeout 60 'services.edge.app:create_app()'"]
