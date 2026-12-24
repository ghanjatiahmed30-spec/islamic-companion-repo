-- Per-channel dedup for the smart queue: one message per user/channel/category/day.
-- Allows a user with both Telegram and verified Email to receive both channels (delivery_log is per-channel too).
ALTER TABLE message_queue DROP CONSTRAINT IF EXISTS message_queue_unique;
ALTER TABLE message_queue ADD CONSTRAINT message_queue_unique
  UNIQUE (user_id, channel, category, day_index);
