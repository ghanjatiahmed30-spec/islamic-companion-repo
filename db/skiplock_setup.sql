INSERT INTO users (telegram_chat_id, status, timezone) VALUES (999300001,'active','Africa/Tunis')
ON CONFLICT (telegram_chat_id) DO NOTHING;
INSERT INTO message_queue (user_id, channel, category, day_index, message, scheduled_at, status)
SELECT u.id,'telegram','morning', g, 'LOCK TEST', now() - interval '1 minute', 'pending'
FROM users u CROSS JOIN generate_series(1,10) g
WHERE u.telegram_chat_id=999300001
ON CONFLICT DO NOTHING;
