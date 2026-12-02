# ==============================================================================
# TravelOps AI - Frontend Dockerfile (Multi-stage build)
# ==============================================================================

FROM node:20-alpine AS builder

WORKDIR /app

COPY frontend/package.json ./
RUN npm install

COPY frontend/ ./
RUN npm run build

# Production web server
FROM nginx:alpine AS runner

# --- OCI image metadata (populated by CI via --build-arg) ---
ARG VCS_REF=local
ARG BUILD_DATE=unknown
ARG VERSION=dev
LABEL org.opencontainers.image.title="TravelOps AI Frontend" \
      org.opencontainers.image.description="Agentic AI + RAG + GraphRAG travel operations platform (Frontend)" \
      org.opencontainers.image.source="https://github.com/OWNER/REPO" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.version="${VERSION}"


COPY --from=builder /app/dist /usr/share/nginx/html
COPY infrastructure/docker/nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

HEALTHCHECK --interval=15s --timeout=5s --start-period=5s --retries=3 \
    CMD wget -qO- http://127.0.0.1/ || exit 1

CMD ["nginx", "-g", "daemon off;"]
