BEGIN;
SELECT id FROM message_queue WHERE status='pending' AND scheduled_at<=now() ORDER BY scheduled_at LIMIT 3 FOR UPDATE SKIP LOCKED;
SELECT pg_sleep(6);
COMMIT;
