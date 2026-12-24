-- Smart message queue for low-resource hosts (Render Free 512MB / 0.1 CPU)
CREATE TABLE IF NOT EXISTS message_queue (
  id BIGSERIAL PRIMARY KEY,
  user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  channel TEXT NOT NULL CHECK (channel IN ('telegram','email')),
  category TEXT NOT NULL CHECK (category IN ('morning','midday','evening','night')),
  day_index INTEGER NOT NULL,
  content_id TEXT,
  message TEXT,
  scheduled_at TIMESTAMPTZ NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','sent','failed')),
  attempts INTEGER NOT NULL DEFAULT 0,
  error TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  sent_at TIMESTAMPTZ,
  CONSTRAINT message_queue_unique UNIQUE (user_id, channel, category, day_index)
);

CREATE INDEX IF NOT EXISTS idx_message_queue_status_sched ON message_queue(status, scheduled_at);

-- Keep the existing settings table for MAX_USERS / BATCH_SIZE defaults
INSERT INTO app_settings (key,value) VALUES ('max_users','200') ON CONFLICT (key) DO NOTHING;
INSERT INTO app_settings (key,value) VALUES ('batch_size','25') ON CONFLICT (key) DO NOTHING;
