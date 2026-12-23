-- Strict per-category time windows + expired queue status
ALTER TABLE message_queue DROP CONSTRAINT IF EXISTS message_queue_status_check;
ALTER TABLE message_queue ADD CONSTRAINT message_queue_status_check
  CHECK (status IN ('pending','sent','failed','expired'));
ALTER TABLE message_queue ADD COLUMN IF NOT EXISTS window_end TIMESTAMPTZ;

INSERT INTO app_settings (key,value) VALUES
  ('window_morning_start','05:30'),('window_morning_end','07:30'),
  ('window_midday_start','11:30'),('window_midday_end','13:30'),
  ('window_evening_start','17:00'),('window_evening_end','19:30'),
  ('window_night_start','20:30'),('window_night_end','22:30'),
  ('cycle_repeat','true'),
  ('queue_backlog_threshold','500')
ON CONFLICT (key) DO NOTHING;
