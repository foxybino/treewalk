# Stage 1: Build React frontend
FROM node:26-trixie-slim AS frontend-build
WORKDIR /src/frontend
COPY frontend/package.json ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Stage 2: Python FastAPI runtime
FROM python:3.15-slim-trixie AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TREEWALK_DATA_DIR=/data \
    TREEWALK_STATIC_DIR=/app/static \
    TREEWALK_AUTH_MODE=headers

COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
COPY backend/migrations ./migrations
COPY --from=frontend-build /src/frontend/dist ./static

RUN useradd -r -u 10001 treewalk && \
    mkdir -p /data/media && \
    chown -R treewalk:treewalk /app /data

USER treewalk
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
