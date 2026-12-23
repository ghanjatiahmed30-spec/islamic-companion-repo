#!/bin/sh
# Worker-only entrypoint: never serves webhooks, never runs the queue producer.
set -e

export N8N_PORT="${PORT:-5678}"
export N8N_HOST="${N8N_HOST:-localhost}"
export N8N_PROTOCOL="${N8N_PROTOCOL:-https}"
export N8N_PROXY_HOPS="${N8N_PROXY_HOPS:-1}"
# No production webhooks on this instance (safety with a shared database).
export N8N_DISABLE_PRODUCTION_WEBHOOKS="${N8N_DISABLE_PRODUCTION_WEBHOOKS:-true}"

if [ -n "$NEON_DATABASE_URL" ]; then
  eval "$(node -e '
    const u = new URL(process.env.NEON_DATABASE_URL.trim());
    const vals = {
      DB_TYPE: "postgresdb",
      DB_POSTGRESDB_HOST: u.hostname,
      DB_POSTGRESDB_PORT: u.port || "5432",
      DB_POSTGRESDB_DATABASE: u.pathname.replace(/^\//, ""),
      DB_POSTGRESDB_USER: decodeURIComponent(u.username),
      DB_POSTGRESDB_PASSWORD: decodeURIComponent(u.password),
      DB_POSTGRESDB_SSL_ENABLED: "true",
      DB_POSTGRESDB_SSL_REJECT_UNAUTHORIZED: "false"
    };
    for (const [k, v] of Object.entries(vals)) {
      console.log("export " + k + "=\x27" + String(v).replace(/\x27/g, "\x27\\\x27\x27") + "\x27");
    }
  ')"
fi

# Import ONLY the queue worker (idempotent by fixed ID).
WORKER_FILE="/data/workflows/workflow_9_queue_worker.json"
if [ -f "$WORKER_FILE" ]; then
  n8n import:workflow --input="$WORKER_FILE" || true
fi

# Optional activation (explicit opt-in only; default off).
if [ "$ACTIVATE_WORKER" = "true" ]; then
  echo "ACTIVATE_WORKER=true -> activating queue worker"
  n8n publish:workflow --id=GLOBALCOMPQUEUEW01 2>/dev/null || n8n update:workflow --id=GLOBALCOMPQUEUEW01 --active=true || true
fi

exec n8n start
