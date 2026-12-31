-- Justified performance indexes for hot library, dashboard, and analytics queries
CREATE INDEX IF NOT EXISTS idx_library_user_updated ON library_items(user_id, updated_at);
CREATE INDEX IF NOT EXISTS idx_library_user_added ON library_items(user_id, added_at);
CREATE INDEX IF NOT EXISTS idx_watch_progress_user_watched ON watch_progress(user_id, watched);
CREATE INDEX IF NOT EXISTS idx_ratings_user_title ON ratings_reviews(user_id, title_id);
CREATE INDEX IF NOT EXISTS idx_title_credits_title_role ON title_credits(title_id, role_type);
