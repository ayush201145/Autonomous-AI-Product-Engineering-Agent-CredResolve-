FROM python:3.11-slim

WORKDIR /app

COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

COPY backend /app/backend
COPY sample_app /app/sample_app

WORKDIR /app/backend
RUN mkdir -p /app/backend/data /app/sandbox_runs

ENV SANDBOX_SOURCE_ROOT=/app/sample_app
ENV SANDBOX_WORK_DIR=/app/sandbox_runs

EXPOSE 8000

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
