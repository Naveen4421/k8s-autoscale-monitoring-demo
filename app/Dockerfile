# ── Build stage ────────────────────────────────────────────────────────────
FROM python:3.12-slim AS builder

WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# ── Runtime stage ───────────────────────────────────────────────────────────
FROM python:3.12-slim

# Non-root user for security
RUN groupadd -r appuser && useradd -r -g appuser appuser

WORKDIR /app

# Copy installed packages from builder
COPY --from=builder /install /usr/local

COPY app.py .

# Drop privileges
USER appuser

ENV PORT=8080 \
    APP_VERSION=1.0.0 \
    APP_ENV=production \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

EXPOSE 8080

# Gunicorn with 4 workers
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--workers", "4", \
    "--timeout", "30", "--access-logfile", "-", "app:app"]