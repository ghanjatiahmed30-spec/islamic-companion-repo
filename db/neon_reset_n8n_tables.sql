-- Removes ONLY n8n's own (broken) tables from the shared Neon database.
-- Keeps all application tables. Needed because a previous n8n start wrote
-- deployment keys encrypted with an older N8N_ENCRYPTION_KEY.
DO $$
DECLARE r record;
BEGIN
  FOR r IN
    SELECT tablename FROM pg_tables
    WHERE schemaname='public'
      AND tablename NOT IN (
        'users','user_channels','user_reminder_prefs','email_verification_tokens',
        'content_library','delivery_log','rate_limits','calendar_cache','audit_log',
        'app_settings','message_queue'
      )
  LOOP
    EXECUTE 'DROP TABLE IF EXISTS public.' || quote_ident(r.tablename) || ' CASCADE';
  END LOOP;
END $$;

SELECT 'remaining_tables' AS check, count(*) AS n FROM pg_tables WHERE schemaname='public';
