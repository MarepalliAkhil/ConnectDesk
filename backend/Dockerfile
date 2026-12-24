# Build from the repository root, because the image also needs shared/:
#   docker build -f backend/Dockerfile -t connectdesk-api .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SHARED_DIR=/app/shared \
    PORT=8000

WORKDIR /app/backend
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY shared /app/shared
COPY backend /app/backend
RUN useradd --create-home --uid 10001 app && chown -R app /app
USER app

EXPOSE 8000
# Start: apply migrations, then exactly ONE Daphne process (exec, so it receives Render's stop signal).
CMD ["sh", "-c", "python manage.py migrate --noinput && exec daphne -b 0.0.0.0 -p ${PORT} config.asgi:application"]
