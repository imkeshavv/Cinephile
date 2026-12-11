export interface Genre {
  id?: number;
  name: string;
  color_hex: string;
}

export interface Credit {
  id?: number;
  name: string;
  role_type: string;
  character_name?: string | null;
  billing_order?: number;
}

export interface Episode {
  id: number;
  title_id: number;
  season_id: number;
  season_number: number;
  episode_number: number;
  name: string;
  overview?: string | null;
  air_date?: string | null;
  runtime_minutes?: number | null;
  still_url?: string | null;
  watched: boolean;
  watch_count: number;
  repeat_count: number;
  last_watched_at?: string | null;
  user_notes?: string | null;
}

export interface Season {
  id: number;
  title_id: number;
  season_number: number;
  name?: string | null;
  overview?: string | null;
  air_date?: string | null;
  poster_url?: string | null;
  episode_count: number;
  watched_count: number;
  episodes: Episode[];
}

export interface LibraryTitle {
  id: number;
  media_type: "movie" | "series" | "anime";
  title: string;
  original_title?: string | null;
  release_date?: string | null;
  release_year?: number | null;
  finale_date?: string | null;
  series_status?: string | null;
  official_runtime_minutes?: number | null;
  overview?: string | null;
  poster_url?: string | null;
  backdrop_url?: string | null;
  status: string;
  is_favorite: boolean;
  in_watchlist: boolean;
  user_rating?: number | null;
  external_rating?: number | null;
  genres: Genre[];
  directors?: string[];
}

export interface WatchSession {
  id: number;
  title_id: number;
  title?: string;
  media_type?: string;
  release_year?: number | null;
  poster_url?: string | null;
  watched_at: string;
  actual_minutes_watched: number;
  episodes_watched_count: number;
  episode_ids?: number[];
  completion_percentage: number;
  is_partial: boolean;
  is_rewatch: boolean;
  rewatch_number?: number;
  notes?: string | null;
  source?: string;
}

export interface RecommendationItem {
  title_id: number;
  title: string;
  media_type: string;
  release_year?: number | null;
  genres: string[];
  runtime_minutes?: number | null;
  poster_url?: string | null;
  category: string;
  match_score: number;
  match_score_note: string;
  explanation: string;
  similar_watched_titles: string[];
  watch_status: string;
  director_or_franchise?: string | null;
}
