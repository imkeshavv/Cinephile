ALTER TABLE users ADD COLUMN subscription_start_at TEXT;
ALTER TABLE users ADD COLUMN payment_status TEXT DEFAULT 'unpaid';
ALTER TABLE users ADD COLUMN payment_reference TEXT;

CREATE TABLE IF NOT EXISTS login_otp_verifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    otp_hash TEXT NOT NULL,
    attempts INTEGER DEFAULT 0,
    max_attempts INTEGER DEFAULT 5,
    expires_at TEXT NOT NULL,
    last_sent_at TEXT NOT NULL,
    used_at TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_login_otp_email ON login_otp_verifications(email);
