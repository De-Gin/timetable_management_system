# syntax=docker/dockerfile:1
FROM python:3.11-slim AS base

# Environment tweaks: no pyc, unbuffered stdout, no pip cache in the image.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# System dependencies:
#   libgomp1  — required at runtime by ortools (OpenMP)
#   libpq5    — required at runtime by psycopg2-binary (PostgreSQL client)
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 libpq5 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy requirements first so the pip layer is cached across code changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 5000

# Two workers is enough for a demo; scale via docker-compose or an env var.
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "2", "app:app"]
