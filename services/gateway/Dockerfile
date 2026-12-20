FROM python:3.11-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000

COPY services/requirements-service.txt ./requirements-service.txt
RUN pip install --no-cache-dir -r requirements-service.txt

COPY services/common ./services/common
COPY services/gateway ./services/gateway
COPY phase-1-web-demo/frontend ./phase-1-web-demo/frontend

EXPOSE 8000

CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "--threads", "4", "--timeout", "120", "services.gateway.app:app"]
