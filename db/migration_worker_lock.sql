-- Worker-only deployment: atomic claiming with FOR UPDATE SKIP LOCKED
ALTER TABLE message_queue DROP CONSTRAINT IF EXISTS message_queue_status_check;
ALTER TABLE message_queue ADD CONSTRAINT message_queue_status_check
  CHECK (status IN ('pending','processing','sent','failed','expired'));
ALTER TABLE message_queue ADD COLUMN IF NOT EXISTS processing_at TIMESTAMPTZ;
CREATE INDEX IF NOT EXISTS idx_message_queue_pending ON message_queue(scheduled_at) WHERE status='pending';
