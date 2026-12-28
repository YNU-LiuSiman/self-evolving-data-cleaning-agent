# CleanVault DataVerse - Production Docker Image (linux/amd64)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    MEMAGENT_SANDBOX_MEMORY_MB=1024

WORKDIR /app

# Install Python dependencies
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# Copy lightweight upstream ai-data-science-team package and install without extra deps
COPY external/ai-data-science-team /app/external/ai-data-science-team
RUN pip install --no-cache-dir -e /app/external/ai-data-science-team --no-deps

# Copy pruned UniClean benchmark datasets & official evaluator
COPY external/Uniclean-bench-Result/evaluate_result.py /app/external/Uniclean-bench-Result/evaluate_result.py
COPY external/Uniclean-bench-Result/datasets_and_rules /app/external/Uniclean-bench-Result/datasets_and_rules

# Copy CleanVault backend, core memory engine, prebuilt frontend & baseline archives
COPY project /app/project
COPY web/backend /app/web/backend
COPY web/frontend/dist /app/web/frontend/dist
COPY data/memories /app/data/memories
COPY data/traces /app/data/traces
COPY docs/figures /app/docs/figures
COPY docs/results /app/docs/results

# Persistent runtime directory (mounted to named volume in compose.yaml)
RUN mkdir -p /app/data/web

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "web.backend.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
