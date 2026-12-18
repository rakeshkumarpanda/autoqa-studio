# AutoQA Studio: one container with the API, the web app and a browser for exploration.
FROM node:22-bookworm-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci || npm install
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SPECPILOT_DATA_DIR=/data SPECPILOT_WEB_DIR=/app/frontend/dist \
    SPECPILOT_ALLOW_LOCAL_REPOS=1
# Git for repos, Node and Java so generated JS, TS and Java frameworks can run inside the container.
RUN apt-get update && apt-get install -y --no-install-recommends git nodejs npm openjdk-17-jdk-headless maven \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt pytest pytest-playwright selenium requests python-dotenv \
    && python -m playwright install --with-deps chromium
COPY backend/ backend/
COPY demo/ demo/
COPY docs/ docs/
COPY --from=web /web/dist frontend/dist
WORKDIR /app/backend
VOLUME ["/data"]
EXPOSE 8000
CMD ["uvicorn", "specpilot.main:app", "--host", "0.0.0.0", "--port", "8000"]
