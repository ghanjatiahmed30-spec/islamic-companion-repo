DELETE FROM message_queue WHERE user_id IN (SELECT id FROM users WHERE telegram_chat_id=999300001);
DELETE FROM user_channels WHERE user_id IN (SELECT id FROM users WHERE telegram_chat_id=999300001);
DELETE FROM user_reminder_prefs WHERE user_id IN (SELECT id FROM users WHERE telegram_chat_id=999300001);
DELETE FROM users WHERE telegram_chat_id=999300001;
