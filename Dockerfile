FROM node:22-alpine AS frontend
WORKDIR /build
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UPLOAD_DIR=/data/uploads FRONTEND_DIST=/app/frontend/dist
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py worker.py ocr.py study_tools.py citation_verification.py schema.sql init_db.py demo_seed.py start.sh ./
COPY --from=frontend /build/dist /app/frontend/dist
RUN mkdir -p /data/uploads && chmod +x /app/start.sh
EXPOSE 8000
CMD ["/app/start.sh"]
