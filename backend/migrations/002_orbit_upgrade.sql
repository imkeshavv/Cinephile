-- ORBIT Upgrade Migration (002)
-- Preserves all existing Cinephile OS data while adding:
-- 1. Admin/Guest auth columns & guest_sessions
-- 2. Seconds-based duration columns (backfilled from existing minutes)
-- 3. 'pending' status support in library_items & season-level watch_status
-- 4. recommendation_feedback & security audit_logs

-- Users: role, password_hash, is_active
ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'admin';
ALTER TABLE users ADD COLUMN password_hash TEXT;
ALTER TABLE users ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1;

-- Guest sessions (read-only named sessions)
CREATE TABLE IF NOT EXISTS guest_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guest_name TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    expires_at TEXT NOT NULL
);

-- Titles & Episodes: seconds-precision runtime columns
ALTER TABLE titles ADD COLUMN official_runtime_seconds INTEGER;
UPDATE titles SET official_runtime_seconds = official_runtime_minutes * 60 WHERE official_runtime_minutes IS NOT NULL AND official_runtime_seconds IS NULL;

ALTER TABLE episodes ADD COLUMN runtime_seconds INTEGER;
UPDATE episodes SET runtime_seconds = runtime_minutes * 60 WHERE runtime_minutes IS NOT NULL AND runtime_seconds IS NULL;

-- Seasons: independent watch_status (watched, watching, watchlist, pending, plan_to_watch, dropped, on_hold)
ALTER TABLE seasons ADD COLUMN watch_status TEXT NOT NULL DEFAULT 'plan_to_watch';

-- Viewing events, watch sessions, watch progress: seconds-precision columns
ALTER TABLE viewing_events ADD COLUMN total_actual_seconds INTEGER NOT NULL DEFAULT 0;
UPDATE viewing_events SET total_actual_seconds = total_actual_minutes * 60 WHERE total_actual_minutes > 0 AND total_actual_seconds = 0;

ALTER TABLE watch_sessions ADD COLUMN actual_seconds_watched INTEGER NOT NULL DEFAULT 0;
UPDATE watch_sessions SET actual_seconds_watched = actual_minutes_watched * 60 WHERE actual_minutes_watched > 0 AND actual_seconds_watched = 0;

ALTER TABLE watch_progress ADD COLUMN seconds_watched INTEGER NOT NULL DEFAULT 0;
UPDATE watch_progress SET seconds_watched = minutes_watched * 60 WHERE minutes_watched > 0 AND seconds_watched = 0;

-- Library items: add in_pending and expand status CHECK to include 'pending'
CREATE TABLE IF NOT EXISTS library_items_new (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'plan_to_watch' CHECK (
        status IN ('watched', 'watching', 'plan_to_watch', 'watchlist', 'pending', 'dropped', 'on_hold')
    ),
    is_favorite INTEGER NOT NULL DEFAULT 0,
    in_watchlist INTEGER NOT NULL DEFAULT 0,
    in_pending INTEGER NOT NULL DEFAULT 0,
    custom_notes TEXT,
    added_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(user_id, title_id)
);

INSERT INTO library_items_new (id, user_id, title_id, status, is_favorite, in_watchlist, in_pending, custom_notes, added_at, updated_at)
SELECT id, user_id, title_id, status, is_favorite, in_watchlist, 0, custom_notes, added_at, updated_at FROM library_items;

DROP TABLE library_items;
ALTER TABLE library_items_new RENAME TO library_items;

CREATE INDEX IF NOT EXISTS idx_library_user_status ON library_items(user_id, status);
CREATE INDEX IF NOT EXISTS idx_library_favorite ON library_items(user_id, is_favorite);

-- Recommendation feedback for ML/hybrid recommender
CREATE TABLE IF NOT EXISTS recommendation_feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title_id INTEGER REFERENCES titles(id) ON DELETE CASCADE,
    external_tmdb_id TEXT,
    title_name TEXT NOT NULL,
    feedback_type TEXT NOT NULL CHECK (feedback_type IN ('like', 'dislike', 'not_interested', 'already_watched')),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_rec_feedback_user ON recommendation_feedback(user_id, title_id);

-- Security & system audit logs
CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    actor_role TEXT NOT NULL,
    actor_name TEXT NOT NULL,
    event_type TEXT NOT NULL,
    resource_type TEXT,
    resource_id TEXT,
    details_json TEXT NOT NULL DEFAULT '{}',
    ip_address TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_created ON audit_logs(created_at);
