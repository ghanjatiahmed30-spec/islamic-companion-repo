# Render-ready image: runs n8n only.
# Configuration comes from environment variables set in Render
# (never baked into the image):
#   N8N_ENCRYPTION_KEY, WEBHOOK_URL, NEON_DATABASE_URL,
#   TELEGRAM_BOT_TOKEN, SMTP_HOST/SMTP_PORT/SMTP_PASSWORD, ADMIN_EMAIL,
#   N8N_HOST, N8N_PROTOCOL
# Official n8n image from Docker Hub (avoids docker.n8n.io rate limits).
# Note: public.ecr.aws/docker/library/n8n does NOT exist; the official image is n8nio/n8n.
FROM docker.io/n8nio/n8n:latest

USER root
COPY --chown=node:node entrypoint.sh /usr/local/bin/companion-entrypoint.sh
RUN chmod +x /usr/local/bin/companion-entrypoint.sh

ENV N8N_PORT=5678 \
    N8N_HOST=islamic-companion-repo.onrender.com \
    N8N_PROTOCOL=https \
    WEBHOOK_URL=https://islamic-companion-repo.onrender.com/ \
    N8N_EDITOR_BASE_URL=https://islamic-companion-repo.onrender.com/ \
    N8N_PROXY_HOPS=1 \
    GENERIC_TIMEZONE=Africa/Tunis \
    TZ=Africa/Tunis \
    N8N_DIAGNOSTICS_ENABLED=false \
    N8N_RUNNERS_ENABLED=false \
    EXECUTIONS_DATA_PRUNE=true \
    EXECUTIONS_DATA_MAX_AGE=168 \
    NODE_OPTIONS=--max-old-space-size=320 \
    N8N_SECURE_COOKIE=true \
    N8N_CONCURRENCY_PRODUCTION_LIMIT=2

USER node
EXPOSE 5678

# Our wrapper maps Render's $PORT to N8N_PORT, configures Neon and starts n8n.
ENTRYPOINT ["tini", "--", "/usr/local/bin/companion-entrypoint.sh"]
