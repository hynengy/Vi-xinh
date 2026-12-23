FROM python:3.11-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8001

COPY services/requirements-service.txt ./requirements-service.txt
RUN pip install --no-cache-dir -r requirements-service.txt

COPY services/common ./services/common
COPY services/auth_service ./services/auth_service
COPY phase-1-web-demo/backend/core ./phase-1-web-demo/backend/core
COPY phase-1-web-demo/backend/database ./phase-1-web-demo/backend/database
COPY phase-1-web-demo/backend/__init__.py ./phase-1-web-demo/backend/__init__.py

RUN mkdir -p /app/data/services
EXPOSE 8001

CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT:-8001} --workers 2 --threads 4 services.auth_service.app:app"]
