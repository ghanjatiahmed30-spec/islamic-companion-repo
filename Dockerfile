# Northflank-ready image: runs n8n only.
# All configuration comes from environment variables set in Northflank
# (never baked into the image):
#   N8N_ENCRYPTION_KEY, WEBHOOK_URL, TELEGRAM_BOT_TOKEN, SMTP_PASSWORD,
#   ADMIN_EMAIL, NEON_DATABASE_URL, N8N_HOST, N8N_PROTOCOL
FROM docker.n8n.io/n8nio/n8n:latest

ENV N8N_PORT=5678 \
    N8N_PROXY_HOPS=1 \
    GENERIC_TIMEZONE=Africa/Tunis \
    TZ=Africa/Tunis \
    N8N_DIAGNOSTICS_ENABLED=false

EXPOSE 5678

# Default entrypoint/cmd of the official image starts n8n on $N8N_PORT (5678).
