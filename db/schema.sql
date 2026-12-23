-- Global Islamic Companion - Persistent PostgreSQL Schema
-- Free charitable service. Minimal personal data. No secrets stored here.

CREATE TABLE IF NOT EXISTS users (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  telegram_chat_id BIGINT UNIQUE,
  telegram_user_id BIGINT,
  email TEXT UNIQUE,
  email_verified BOOLEAN NOT NULL DEFAULT FALSE,
  first_name TEXT,
  username TEXT,
  preferred_language TEXT NOT NULL DEFAULT 'ar' CHECK (preferred_language IN ('ar','en','fr')),
  country TEXT,
  timezone TEXT NOT NULL DEFAULT 'Africa/Tunis',
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','paused','unsubscribed')),
  consent_at TIMESTAMPTZ,
  quiet_hours_start TIME,
  quiet_hours_end TIME,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  last_delivery_status TEXT
);

CREATE INDEX IF NOT EXISTS idx_users_status ON users(status);
CREATE INDEX IF NOT EXISTS idx_users_timezone ON users(timezone);

CREATE TABLE IF NOT EXISTS user_channels (
  user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  channel TEXT NOT NULL CHECK (channel IN ('telegram','email','whatsapp')),
  enabled BOOLEAN NOT NULL DEFAULT FALSE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, channel)
);

CREATE TABLE IF NOT EXISTS user_reminder_prefs (
  user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  category TEXT NOT NULL CHECK (category IN ('morning','midday','evening','night')),
  enabled BOOLEAN NOT NULL DEFAULT TRUE,
  send_time_local TIME NOT NULL,
  last_sent_date DATE,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, category)
);

CREATE TABLE IF NOT EXISTS email_verification_tokens (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID REFERENCES users(id) ON DELETE CASCADE,
  email TEXT NOT NULL,
  token_hash TEXT NOT NULL UNIQUE,
  purpose TEXT NOT NULL DEFAULT 'verify_email',
  expires_at TIMESTAMPTZ NOT NULL,
  used_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_email_tokens_expiry ON email_verification_tokens(expires_at);

CREATE TABLE IF NOT EXISTS content_library (
  id TEXT PRIMARY KEY,
  category TEXT NOT NULL CHECK (category IN ('morning_adhkar','midday_hadith','evening_adhkar','night_adhkar','quran','seerah','prophets_story','companions_story','lesson','dua','calendar_note')),
  level INTEGER NOT NULL DEFAULT 1,
  type TEXT NOT NULL,
  language TEXT NOT NULL DEFAULT 'ar',
  title TEXT,
  arabic_text TEXT,
  translation TEXT,
  source TEXT,
  reference TEXT,
  grading TEXT,
  review_status TEXT NOT NULL DEFAULT 'needs_review' CHECK (review_status IN ('needs_review','approved','rejected')),
  verified_by TEXT,
  verified_at TIMESTAMPTZ,
  active BOOLEAN NOT NULL DEFAULT FALSE,
  sort_order INTEGER NOT NULL DEFAULT 1,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_content_category ON content_library(category, sort_order);

CREATE TABLE IF NOT EXISTS delivery_log (
  id BIGSERIAL PRIMARY KEY,
  user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  channel TEXT NOT NULL CHECK (channel IN ('telegram','email','whatsapp')),
  category TEXT NOT NULL CHECK (category IN ('morning','midday','evening','night','system')),
  content_id TEXT,
  delivery_date DATE NOT NULL DEFAULT CURRENT_DATE,
  scheduled_for TIMESTAMPTZ,
  sent_at TIMESTAMPTZ,
  status TEXT NOT NULL CHECK (status IN ('queued','sent','failed','skipped')),
  retry_count INTEGER NOT NULL DEFAULT 0,
  error TEXT
);
-- Hard prevention of duplicate deliveries per user/channel/category/day
CREATE UNIQUE INDEX IF NOT EXISTS idx_delivery_unique_day
  ON delivery_log(user_id, channel, category, delivery_date)
  WHERE status = 'sent';
CREATE UNIQUE INDEX IF NOT EXISTS idx_delivery_queued_day
  ON delivery_log(user_id, channel, category, delivery_date)
  WHERE status = 'queued';


CREATE TABLE IF NOT EXISTS rate_limits (
  rate_key TEXT PRIMARY KEY,
  window_start TIMESTAMPTZ NOT NULL DEFAULT now(),
  hits INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS calendar_cache (
  calendar_date DATE PRIMARY KEY,
  hijri_date TEXT,
  source TEXT,
  payload JSONB,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS audit_log (
  id BIGSERIAL PRIMARY KEY,
  user_id UUID,
  action TEXT NOT NULL,
  actor TEXT,
  metadata JSONB,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
