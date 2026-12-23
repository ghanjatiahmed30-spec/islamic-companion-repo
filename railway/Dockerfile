# Railway worker-only image for the Global Islamic Companion.
# Runs only the Queue Worker workflow (no webhooks / no producer).
FROM docker.io/n8nio/n8n:latest

ENV WORKER_ONLY=true \
    N8N_PORT=5678 \
    GENERIC_TIMEZONE=Africa/Tunis \
    TZ=Africa/Tunis \
    N8N_DIAGNOSTICS_ENABLED=false \
    EXECUTIONS_DATA_PRUNE=true \
    EXECUTIONS_DATA_MAX_AGE=72 \
    NODE_OPTIONS=--max-old-space-size=320

USER root
RUN mkdir -p /data/workflows && chown -R node:node /data
COPY --chown=node:node workflows/workflow_9_queue_worker.json /data/workflows/
COPY --chown=node:node worker-entrypoint.sh /usr/local/bin/worker-entrypoint.sh
RUN chmod +x /usr/local/bin/worker-entrypoint.sh

USER node
ENTRYPOINT ["tini", "--", "/usr/local/bin/worker-entrypoint.sh"]
