-- Validate the exact claim query used by Workflow 9
INSERT INTO users (telegram_chat_id, status, timezone) VALUES (999300001,'active','Africa/Tunis')
ON CONFLICT (telegram_chat_id) DO NOTHING;
INSERT INTO message_queue (user_id, channel, category, day_index, message, scheduled_at, status)
SELECT u.id,'telegram','morning', g, 'CLAIM TEST', now() - interval '1 minute', 'pending'
FROM users u CROSS JOIN generate_series(1,2) g WHERE u.telegram_chat_id=999300001
ON CONFLICT DO NOTHING;

WITH claimed AS (
  SELECT id FROM message_queue
  WHERE status='pending' AND scheduled_at <= now()
  ORDER BY scheduled_at
  LIMIT 1
  FOR UPDATE SKIP LOCKED
)
UPDATE message_queue q
SET status='processing', processing_at=now()
FROM claimed c
WHERE q.id = c.id
RETURNING q.id, q.status;

SELECT 'processing_rows' AS check, count(*) AS n FROM message_queue WHERE user_id=(SELECT id FROM users WHERE telegram_chat_id=999300001) AND status='processing';
UPDATE message_queue SET status='pending', processing_at=NULL WHERE user_id=(SELECT id FROM users WHERE telegram_chat_id=999300001);
