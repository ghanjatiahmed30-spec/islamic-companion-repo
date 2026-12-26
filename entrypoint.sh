#!/bin/sh
# Render-compatible entrypoint for n8n.
# - Listens on the port Render provides ($PORT), fallback 5678 locally.
# - Uses Neon (Postgres) as n8n's database when NEON_DATABASE_URL is set.
# - Never prints secrets.
set -e

export N8N_PORT="${PORT:-5678}"
export N8N_HOST="${N8N_HOST:-localhost}"
export N8N_PROTOCOL="${N8N_PROTOCOL:-https}"
export WEBHOOK_URL="${WEBHOOK_URL:-https://${N8N_HOST}/}"
export N8N_PROXY_HOPS="${N8N_PROXY_HOPS:-1}"

if [ -n "$NEON_DATABASE_URL" ]; then
  # Parse the URL into n8n DB_* variables without echoing the URL.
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

# Debug hook used by automated tests: prints only non-secret values.
if [ "${CHECK_ONLY:-false}" = "true" ]; then
  echo "N8N_PORT=$N8N_PORT DB_HOST=$DB_POSTGRESDB_HOST DB_PORT=$DB_POSTGRESDB_PORT DB_NAME=$DB_POSTGRESDB_DATABASE DB_SSL=$DB_POSTGRESDB_SSL_ENABLED"
  exit 0
fi

# One-time recovery hook (opt-in via dashboard env var): creates the
# instance-owner shell user if missing and restores workflow/credential
# ownership to it. Remove N8N_RUN_USER_MANAGEMENT_RESET after use so later
# restarts never clear the owner again.
if [ "${N8N_RUN_USER_MANAGEMENT_RESET:-false}" = "true" ]; then
  echo "Running one-time n8n user-management reset (N8N_RUN_USER_MANAGEMENT_RESET=true)..."
  if ! n8n user-management:reset; then
    echo "ERROR: n8n user-management:reset failed; continuing to start n8n anyway. See log above."
  fi
fi

# Diagnostic heartbeat: confirms this entrypoint is active on Render (non-blocking).
(node -e 'try{const {Client}=require("/usr/local/lib/node_modules/n8n/node_modules/pg");const cs=process.env.NEON_DATABASE_URL||"";if(!cs)process.exit(0);const c=new Client({connectionString:cs,ssl:{rejectUnauthorized:false}});c.connect().then(()=>c.query("INSERT INTO app_settings(key,value,updated_at) VALUES (\x27render_entrypoint_heartbeat\x27,now()::text,now()) ON CONFLICT(key) DO UPDATE SET value=EXCLUDED.value,updated_at=now()")).then(()=>c.end()).catch(()=>{});}catch(e){}' >/dev/null 2>&1 || true) &

# Start the Render-hosted night PDF worker daemon (handles ONLY night queue rows,
# safe with FOR UPDATE SKIP LOCKED; no GitHub Actions dependency).
if [ -f /opt/companion/worker/render_night_worker.py ]; then
  echo "Starting Render night PDF worker daemon..."
  (while true; do
    echo "$(date -u +%FT%TZ) starting night worker" >> /tmp/render_night_worker.log 2>&1
    python3 /opt/companion/worker/render_night_worker.py --loop >> /tmp/render_night_worker.log 2>&1
    echo "$(date -u +%FT%TZ) night worker exited $?, restarting in 10s" >> /tmp/render_night_worker.log 2>&1
    sleep 10
  done) >/dev/null 2>&1 &
fi

exec n8n start
