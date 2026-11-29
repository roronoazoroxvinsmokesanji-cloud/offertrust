# Dockerfile — OfferTrust
# Lightweight Python 3.11-slim image for Google Cloud Run (port 8080)

FROM python:3.11-slim

# Non-root user for security
RUN useradd -m -u 1000 appuser

WORKDIR /app

# Install dependencies first (layer cache)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source
COPY app/ ./app/
COPY seed.py .

# Create uploads directory
RUN mkdir -p uploads && chown -R appuser:appuser /app

USER appuser

# Cloud Run expects PORT env var (defaults to 8080)
ENV PORT=8080

EXPOSE 8080

# Run the app — seed runs automatically on startup via lifespan handler
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
