FROM python:3.11-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8002

COPY services/requirements-service.txt ./requirements-service.txt
RUN pip install --no-cache-dir -r requirements-service.txt

COPY services/common ./services/common
COPY services/receipt_service ./services/receipt_service
COPY phase-1-web-demo/backend/core ./phase-1-web-demo/backend/core
COPY phase-1-web-demo/backend/extractor ./phase-1-web-demo/backend/extractor
COPY phase-1-web-demo/backend/llm ./phase-1-web-demo/backend/llm
COPY phase-1-web-demo/backend/prompts ./phase-1-web-demo/backend/prompts
COPY phase-1-web-demo/backend/__init__.py ./phase-1-web-demo/backend/__init__.py

EXPOSE 8002

CMD ["gunicorn", "--bind", "0.0.0.0:8002", "--workers", "2", "--threads", "4", "--timeout", "120", "services.receipt_service.app:app"]
