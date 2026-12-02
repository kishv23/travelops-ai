# ==============================================================================
# TravelOps AI - Backend Dockerfile (Multi-stage production build)
# ==============================================================================

FROM python:3.11-slim AS builder

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml .
COPY backend ./backend
RUN pip install --no-cache-dir --upgrade pip setuptools wheel && \
    pip install --no-cache-dir .

# Optional on-prem neural voice for Forge (Piper). Off by default; enable with ENABLE_PIPER=true in .env
ARG ENABLE_PIPER=false
RUN if [ "$ENABLE_PIPER" = "true" ]; then pip install --no-cache-dir piper-tts; fi

# Final runtime image
FROM python:3.11-slim AS runner

# --- OCI image metadata (populated by CI via --build-arg) ---
ARG VCS_REF=local
ARG BUILD_DATE=unknown
ARG VERSION=dev
LABEL org.opencontainers.image.title="TravelOps AI Backend" \
      org.opencontainers.image.description="Agentic AI + RAG + GraphRAG travel operations platform (Backend)" \
      org.opencontainers.image.source="https://github.com/OWNER/REPO" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.version="${VERSION}"


WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app:/app/backend \
    PORT=8000

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Create non-root system user
RUN groupadd -r travelops && useradd -r -g travelops -d /app -s /sbin/nologin travelops

# Copy installed python site-packages from builder
COPY --from=builder /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

# Optional Piper voice model download (needs internet access during the build)
ARG ENABLE_PIPER=false
ARG PIPER_VOICE_URL=https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_GB/alan/medium/en_GB-alan-medium.onnx
RUN if [ "$ENABLE_PIPER" = "true" ]; then \
      mkdir -p /app/ml/voices && \
      (curl -fsSL "$PIPER_VOICE_URL" -o /app/ml/voices/forge.onnx && \
       curl -fsSL "$PIPER_VOICE_URL.json" -o /app/ml/voices/forge.onnx.json) || \
      (echo "Piper voice download failed - Forge will use the browser voice" && rm -f /app/ml/voices/forge.onnx*); \
    fi

# Copy backend application code, data, and ML artifacts
COPY backend /app/backend
COPY ingestion /app/ingestion
COPY ml /app/ml
COPY data /app/data
COPY scripts /app/scripts

RUN chown -R travelops:travelops /app

USER travelops

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
