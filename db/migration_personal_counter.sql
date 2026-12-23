-- Personal day counter + landing/telegram linking (idempotent)
ALTER TABLE users ADD COLUMN IF NOT EXISTS start_date DATE NOT NULL DEFAULT CURRENT_DATE;
ALTER TABLE users ADD COLUMN IF NOT EXISTS cycle_length INTEGER NOT NULL DEFAULT 30;
ALTER TABLE users ADD COLUMN IF NOT EXISTS telegram_link_token TEXT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS email_link_token TEXT;
CREATE INDEX IF NOT EXISTS idx_users_tg_link ON users(telegram_link_token) WHERE telegram_link_token IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_users_start_date ON users(start_date);
-- Delivery log keeps the personal day for auditing; uniqueness stays per day/channel/category
ALTER TABLE delivery_log ADD COLUMN IF NOT EXISTS day_index INTEGER;
-- Simple key/value settings (e.g. cycle_restart = true/false)
CREATE TABLE IF NOT EXISTS app_settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO app_settings (key,value) VALUES ('cycle_restart','true') ON CONFLICT (key) DO NOTHING;
