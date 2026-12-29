ALTER TABLE users ADD COLUMN is_email_verified INTEGER NOT NULL DEFAULT 1;
ALTER TABLE users ADD COLUMN email_verified_at TEXT;
