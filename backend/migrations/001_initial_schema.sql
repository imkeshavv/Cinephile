-- Cinephile OS — Normalized Relational Schema (26+ Core Tables)
-- Compatible with SQLite (local dev/desktop) and PostgreSQL (production)

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    email TEXT,
    region TEXT NOT NULL DEFAULT 'IN',
    preferred_language TEXT NOT NULL DEFAULT 'en',
    theme TEXT NOT NULL DEFAULT 'dark',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS titles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    media_type TEXT NOT NULL CHECK (media_type IN ('movie', 'series', 'anime')),
    title TEXT NOT NULL,
    original_title TEXT,
    slug TEXT NOT NULL UNIQUE,
    release_date TEXT,
    release_year INTEGER,
    finale_date TEXT,
    series_status TEXT,
    official_runtime_minutes INTEGER,
    overview TEXT,
    tagline TEXT,
    poster_url TEXT,
    backdrop_url TEXT,
    original_language TEXT,
    languages_json TEXT NOT NULL DEFAULT '[]',
    countries_json TEXT NOT NULL DEFAULT '[]',
    production_companies_json TEXT NOT NULL DEFAULT '[]',
    budget INTEGER,
    box_office INTEGER,
    awards_json TEXT NOT NULL DEFAULT '[]',
    themes_json TEXT NOT NULL DEFAULT '[]',
    storytelling_tags_json TEXT NOT NULL DEFAULT '[]',
    external_rating REAL,
    source_confidence REAL NOT NULL DEFAULT 1.0,
    manual_overrides_json TEXT NOT NULL DEFAULT '{}',
    last_explicit_refresh_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS external_ids (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    external_id TEXT NOT NULL,
    url TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(title_id, provider),
    UNIQUE(provider, external_id)
);

CREATE TABLE IF NOT EXISTS people (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    external_tmdb_id TEXT,
    wikidata_id TEXT,
    known_for_department TEXT,
    profile_url TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(name, known_for_department)
);

CREATE TABLE IF NOT EXISTS title_credits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    role_type TEXT NOT NULL CHECK (role_type IN ('director', 'writer', 'cast', 'producer', 'cinematographer', 'composer', 'creator')),
    character_name TEXT,
    billing_order INTEGER DEFAULT 999,
    UNIQUE(title_id, person_id, role_type, character_name)
);

CREATE TABLE IF NOT EXISTS genres (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    color_hex TEXT NOT NULL DEFAULT '#6b7280'
);

CREATE TABLE IF NOT EXISTS title_genres (
    title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    genre_id INTEGER NOT NULL REFERENCES genres(id) ON DELETE CASCADE,
    PRIMARY KEY (title_id, genre_id)
);

CREATE TABLE IF NOT EXISTS seasons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    season_number INTEGER NOT NULL,
    name TEXT,
    overview TEXT,
    air_date TEXT,
    poster_url TEXT,
    episode_count INTEGER NOT NULL DEFAULT 0,
    UNIQUE(title_id, season_number)
);

CREATE TABLE IF NOT EXISTS episodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    season_id INTEGER NOT NULL REFERENCES seasons(id) ON DELETE CASCADE,
    season_number INTEGER NOT NULL,
    episode_number INTEGER NOT NULL,
    name TEXT NOT NULL,
    overview TEXT,
    air_date TEXT,
    runtime_minutes INTEGER,
    still_url TEXT,
    UNIQUE(title_id, season_number, episode_number)
);

CREATE TABLE IF NOT EXISTS title_relationships (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    target_title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    relationship_type TEXT NOT NULL CHECK (
        relationship_type IN ('sequel', 'prequel', 'spin_off', 'remake', 'reboot', 'adaptation', 'shared_universe', 'connected_film', 'connected_series', 'original')
    ),
    franchise_name TEXT,
    release_order INTEGER,
    chronological_order INTEGER,
    franchise_order INTEGER,
    provenance TEXT NOT NULL DEFAULT 'manual',
    confidence REAL NOT NULL DEFAULT 1.0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(source_title_id, target_title_id, relationship_type)
);

CREATE TABLE IF NOT EXISTS library_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'plan_to_watch' CHECK (
        status IN ('watched', 'watching', 'plan_to_watch', 'watchlist', 'dropped', 'on_hold')
    ),
    is_favorite INTEGER NOT NULL DEFAULT 0,
    in_watchlist INTEGER NOT NULL DEFAULT 0,
    custom_notes TEXT,
    added_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(user_id, title_id)
);

CREATE TABLE IF NOT EXISTS custom_lists (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    description TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(user_id, name)
);

CREATE TABLE IF NOT EXISTS custom_list_items (
    list_id INTEGER NOT NULL REFERENCES custom_lists(id) ON DELETE CASCADE,
    title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    position INTEGER NOT NULL DEFAULT 0,
    added_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (list_id, title_id)
);

CREATE TABLE IF NOT EXISTS viewing_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    scope_type TEXT NOT NULL DEFAULT 'title' CHECK (scope_type IN ('title', 'season', 'episode')),
    season_id INTEGER REFERENCES seasons(id) ON DELETE SET NULL,
    episode_id INTEGER REFERENCES episodes(id) ON DELETE SET NULL,
    event_number INTEGER NOT NULL DEFAULT 1,
    is_rewatch INTEGER NOT NULL DEFAULT 0,
    rewatch_number INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'in_progress' CHECK (status IN ('in_progress', 'completed', 'abandoned')),
    started_at TEXT NOT NULL,
    completed_at TEXT,
    total_actual_minutes INTEGER NOT NULL DEFAULT 0,
    completion_percentage REAL NOT NULL DEFAULT 0.0,
    notes TEXT,
    source TEXT NOT NULL DEFAULT 'manual',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS watch_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    viewing_event_id INTEGER REFERENCES viewing_events(id) ON DELETE SET NULL,
    watched_at TEXT NOT NULL,
    started_at TEXT,
    ended_at TEXT,
    actual_minutes_watched INTEGER NOT NULL DEFAULT 0,
    episode_ids_json TEXT NOT NULL DEFAULT '[]',
    episodes_watched_count INTEGER NOT NULL DEFAULT 0,
    completion_percentage REAL NOT NULL DEFAULT 0.0,
    is_partial INTEGER NOT NULL DEFAULT 0,
    is_historical_import INTEGER NOT NULL DEFAULT 0,
    notes TEXT,
    source TEXT NOT NULL DEFAULT 'manual',
    dedupe_hash TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS watch_progress (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    episode_id INTEGER REFERENCES episodes(id) ON DELETE CASCADE,
    watched INTEGER NOT NULL DEFAULT 0,
    watch_count INTEGER NOT NULL DEFAULT 0,
    repeat_count INTEGER NOT NULL DEFAULT 0,
    minutes_watched INTEGER NOT NULL DEFAULT 0,
    last_watched_at TEXT,
    notes TEXT,
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(user_id, title_id, episode_id)
);

CREATE TABLE IF NOT EXISTS ratings_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    rating REAL CHECK (rating >= 0 AND rating <= 10),
    review_text TEXT,
    private_notes TEXT,
    is_spoiler INTEGER NOT NULL DEFAULT 0,
    rated_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(user_id, title_id)
);

CREATE TABLE IF NOT EXISTS rewatch_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    scope_type TEXT NOT NULL DEFAULT 'title' CHECK (scope_type IN ('title', 'season', 'episode')),
    season_id INTEGER REFERENCES seasons(id) ON DELETE SET NULL,
    episode_id INTEGER REFERENCES episodes(id) ON DELETE SET NULL,
    viewing_event_id INTEGER NOT NULL REFERENCES viewing_events(id) ON DELETE CASCADE,
    rewatch_number INTEGER NOT NULL,
    completed_at TEXT NOT NULL,
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS metadata_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 1.0,
    retrieved_at TEXT NOT NULL DEFAULT (datetime('now')),
    conflicts_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS metadata_changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title_id INTEGER NOT NULL REFERENCES titles(id) ON DELETE CASCADE,
    field_name TEXT NOT NULL,
    old_value TEXT,
    new_value TEXT,
    source TEXT NOT NULL,
    is_manual_override INTEGER NOT NULL DEFAULT 0,
    changed_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS import_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    job_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'preview', 'running', 'completed', 'failed')),
    source_filename TEXT,
    total_items INTEGER NOT NULL DEFAULT 0,
    processed_items INTEGER NOT NULL DEFAULT 0,
    imported_items INTEGER NOT NULL DEFAULT 0,
    skipped_duplicates INTEGER NOT NULL DEFAULT 0,
    ambiguous_items INTEGER NOT NULL DEFAULT 0,
    error_count INTEGER NOT NULL DEFAULT 0,
    preview_json TEXT NOT NULL DEFAULT '{}',
    report_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS pdf_exports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    report_type TEXT NOT NULL,
    title TEXT NOT NULL,
    file_path TEXT NOT NULL,
    page_size TEXT NOT NULL DEFAULT 'A4',
    filters_json TEXT NOT NULL DEFAULT '{}',
    options_json TEXT NOT NULL DEFAULT '{}',
    item_count INTEGER NOT NULL DEFAULT 0,
    file_size_bytes INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS export_preferences (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    default_page_size TEXT NOT NULL DEFAULT 'A4',
    include_posters INTEGER NOT NULL DEFAULT 0,
    include_ratings INTEGER NOT NULL DEFAULT 1,
    include_reviews INTEGER NOT NULL DEFAULT 0,
    include_private_notes INTEGER NOT NULL DEFAULT 0,
    include_episode_details INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS taste_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    profile_json TEXT NOT NULL DEFAULT '{}',
    based_on_watched_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS recommendations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title_id INTEGER REFERENCES titles(id) ON DELETE CASCADE,
    external_tmdb_id TEXT,
    title_name TEXT NOT NULL,
    media_type TEXT NOT NULL DEFAULT 'movie',
    release_year INTEGER,
    genres_json TEXT NOT NULL DEFAULT '[]',
    runtime_minutes INTEGER,
    poster_url TEXT,
    category TEXT NOT NULL,
    match_score REAL NOT NULL,
    explanation TEXT NOT NULL,
    similar_watched_json TEXT NOT NULL DEFAULT '[]',
    director_or_franchise TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS agent_conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT 'Cinephile AI Session',
    messages_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS agent_actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    conversation_id INTEGER REFERENCES agent_conversations(id) ON DELETE SET NULL,
    action_name TEXT NOT NULL,
    parameters_json TEXT NOT NULL DEFAULT '{}',
    affected_records_json TEXT NOT NULL DEFAULT '[]',
    sources_json TEXT NOT NULL DEFAULT '[]',
    requires_confirmation INTEGER NOT NULL DEFAULT 0,
    confirmation_token TEXT,
    status TEXT NOT NULL DEFAULT 'completed' CHECK (status IN ('pending_confirmation', 'confirmed', 'rejected', 'completed', 'failed')),
    result_summary TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS agent_memory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    memory_key TEXT NOT NULL,
    memory_value TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'preference',
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(user_id, memory_key)
);

CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Indexes for fast filtering, analytics, and timeline queries
CREATE INDEX IF NOT EXISTS idx_titles_media_type_year ON titles(media_type, release_year);
CREATE INDEX IF NOT EXISTS idx_titles_title ON titles(title);
CREATE INDEX IF NOT EXISTS idx_library_user_status ON library_items(user_id, status);
CREATE INDEX IF NOT EXISTS idx_library_favorite ON library_items(user_id, is_favorite);
CREATE INDEX IF NOT EXISTS idx_episodes_title_season ON episodes(title_id, season_number, episode_number);
CREATE INDEX IF NOT EXISTS idx_viewing_events_user_title ON viewing_events(user_id, title_id, status);
CREATE INDEX IF NOT EXISTS idx_watch_sessions_user_date ON watch_sessions(user_id, watched_at);
CREATE INDEX IF NOT EXISTS idx_watch_sessions_title ON watch_sessions(title_id);
CREATE INDEX IF NOT EXISTS idx_watch_sessions_dedupe ON watch_sessions(dedupe_hash);
CREATE INDEX IF NOT EXISTS idx_watch_progress_user_title ON watch_progress(user_id, title_id);
CREATE INDEX IF NOT EXISTS idx_rewatch_user_title ON rewatch_records(user_id, title_id);
CREATE INDEX IF NOT EXISTS idx_relationships_source ON title_relationships(source_title_id);
CREATE INDEX IF NOT EXISTS idx_relationships_target ON title_relationships(target_title_id);
CREATE INDEX IF NOT EXISTS idx_agent_actions_user_created ON agent_actions(user_id, created_at);
