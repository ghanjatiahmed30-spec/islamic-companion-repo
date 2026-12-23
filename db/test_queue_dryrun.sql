-- Dry-run for the smart queue (no real sending). Rolled back at the end.
BEGIN;
-- test user
INSERT INTO users (telegram_chat_id, status, timezone) VALUES (999200001,'active','Africa/Tunis')
ON CONFLICT (telegram_chat_id) DO NOTHING;

-- 100 dummy queued messages (25 days x 4 categories), scheduled in the past
INSERT INTO message_queue (user_id, channel, category, day_index, content_id, message, scheduled_at, status)
SELECT u.id, 'telegram', c.cat, d.day, 'test_'||d.day||'_'||c.cat, 'TEST MESSAGE', now() - interval '1 minute', 'pending'
FROM users u
CROSS JOIN generate_series(1,25) AS d(day)
CROSS JOIN (VALUES ('morning'),('midday'),('evening'),('night')) AS c(cat)
WHERE u.telegram_chat_id = 999200001
ON CONFLICT DO NOTHING;

SELECT 'seeded' AS step, count(*) AS pending FROM message_queue q JOIN users u ON u.id=q.user_id WHERE u.telegram_chat_id=999200001 AND q.status='pending';

-- Run 1: worker picks BATCH_SIZE=25
WITH batch AS (
  SELECT q.id FROM message_queue q
  WHERE q.status='pending' AND q.scheduled_at <= now()
  ORDER BY q.scheduled_at LIMIT 25
)
SELECT 'run1_batch' AS step, count(*) AS picked FROM batch;

-- Simulate sends: 20 succeed, 5 fail once (attempts=1, back to pending)
WITH batch AS (
  SELECT q.id FROM message_queue q
  WHERE q.status='pending' AND q.scheduled_at <= now()
  ORDER BY q.scheduled_at LIMIT 25
), ranked AS (SELECT id, row_number() OVER (ORDER BY id) rn FROM batch)
UPDATE message_queue m SET status = CASE WHEN r.rn <= 20 THEN 'sent' ELSE 'pending' END,
  sent_at = CASE WHEN r.rn <= 20 THEN now() END,
  attempts = CASE WHEN r.rn <= 20 THEN m.attempts ELSE m.attempts + 1 END,
  error = CASE WHEN r.rn <= 20 THEN NULL ELSE 'simulated failure' END
FROM ranked r WHERE m.id = r.id;

SELECT 'after_run1' AS step, q.status, count(*) FROM message_queue q JOIN users u ON u.id=q.user_id
WHERE u.telegram_chat_id=999200001 GROUP BY q.status ORDER BY q.status;

-- Run 2: retried rows are picked again by the same query
SELECT 'run2_batch' AS step, count(*) AS picked FROM (
  SELECT q.id FROM message_queue q WHERE q.status='pending' AND q.scheduled_at <= now() ORDER BY q.scheduled_at LIMIT 25
) x;

-- Simulate 2 more failures for one row -> attempts reaches 3 -> failed
UPDATE message_queue SET attempts = 3, status='failed', error='max attempts'
WHERE id = (SELECT q.id FROM message_queue q JOIN users u ON u.id=q.user_id
            WHERE u.telegram_chat_id=999200001 AND q.status='pending' ORDER BY q.scheduled_at LIMIT 1);

SELECT 'final' AS step, q.status, count(*) FROM message_queue q JOIN users u ON u.id=q.user_id
WHERE u.telegram_chat_id=999200001 GROUP BY q.status ORDER BY q.status;

-- Duplicate guard: same (user, category, day_index) is rejected
INSERT INTO message_queue (user_id, channel, category, day_index, message, scheduled_at, status)
SELECT u.id, 'telegram', 'morning', 1, 'DUPLICATE', now(), 'pending'
FROM users u WHERE u.telegram_chat_id=999200001
ON CONFLICT DO NOTHING;
SELECT 'dup_guard' AS step, count(*) AS rows_for_day1_morning FROM message_queue q JOIN users u ON u.id=q.user_id
WHERE u.telegram_chat_id=999200001 AND q.category='morning' AND q.day_index=1;

ROLLBACK;
