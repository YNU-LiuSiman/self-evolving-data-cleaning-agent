# Multi-stage Dockerfile for deploying CleanVault Observatory on any cloud server (ECS / Docker)
FROM node:22-alpine AS frontend-build
WORKDIR /app/web/frontend
COPY web/frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY web/frontend ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY requirements.txt web/backend/requirements-web.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-web.txt

COPY project ./project
COPY patches ./patches
COPY scripts ./scripts
COPY data/memories ./data/memories
COPY data/traces ./data/traces
COPY docs ./docs
COPY web/backend ./web/backend
COPY web/__init__.py ./web/__init__.py
COPY --from=frontend-build /app/web/frontend/dist ./web/frontend/dist

EXPOSE 8000
CMD ["uvicorn", "web.backend.app:app", "--host", "0.0.0.0", "--port", "8000"]
