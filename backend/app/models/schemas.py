"""Validated API request and response schemas (Pydantic v1/v2 compatible)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class CreditInput(BaseModel):
    name: str
    role_type: str = "cast"  # director, writer, cast, producer, cinematographer, composer, creator
    character_name: Optional[str] = None
    billing_order: int = 999
    external_tmdb_id: Optional[str] = None


class EpisodeInput(BaseModel):
    season_number: int = Field(..., ge=0)
    episode_number: int = Field(..., ge=1)
    name: str
    overview: Optional[str] = None
    air_date: Optional[str] = None
    runtime_minutes: Optional[int] = Field(None, ge=1)
    still_url: Optional[str] = None


class SeasonInput(BaseModel):
    season_number: int = Field(..., ge=0)
    name: Optional[str] = None
    overview: Optional[str] = None
    air_date: Optional[str] = None
    poster_url: Optional[str] = None
    episodes: List[EpisodeInput] = Field(default_factory=list)


class TitleCreateRequest(BaseModel):
    media_type: str = Field(..., regex="^(movie|series|anime)$")
    title: str = Field(..., min_length=1, max_length=300)
    original_title: Optional[str] = None
    release_date: Optional[str] = None
    release_year: Optional[int] = Field(None, ge=1888, le=2100)
    finale_date: Optional[str] = None
    series_status: Optional[str] = None
    official_runtime_minutes: Optional[int] = Field(None, ge=1)
    overview: Optional[str] = None
    tagline: Optional[str] = None
    poster_url: Optional[str] = None
    backdrop_url: Optional[str] = None
    original_language: Optional[str] = None
    languages: List[str] = Field(default_factory=list)
    countries: List[str] = Field(default_factory=list)
    production_companies: List[str] = Field(default_factory=list)
    budget: Optional[int] = None
    box_office: Optional[int] = None
    awards: List[str] = Field(default_factory=list)
    themes: List[str] = Field(default_factory=list)
    storytelling_tags: List[str] = Field(default_factory=list)
    genres: List[str] = Field(default_factory=list)
    credits: List[CreditInput] = Field(default_factory=list)
    seasons: List[SeasonInput] = Field(default_factory=list)
    external_ids: Dict[str, str] = Field(default_factory=dict)
    status: str = "plan_to_watch"
    is_favorite: bool = False
    in_watchlist: bool = False
    in_pending: bool = False
    custom_notes: Optional[str] = None


class TitleUpdateRequest(BaseModel):
    title: Optional[str] = None
    original_title: Optional[str] = None
    release_date: Optional[str] = None
    release_year: Optional[int] = None
    finale_date: Optional[str] = None
    series_status: Optional[str] = None
    official_runtime_minutes: Optional[int] = None
    overview: Optional[str] = None
    poster_url: Optional[str] = None
    backdrop_url: Optional[str] = None
    languages: Optional[List[str]] = None
    countries: Optional[List[str]] = None
    genres: Optional[List[str]] = None
    themes: Optional[List[str]] = None
    storytelling_tags: Optional[List[str]] = None
    status: Optional[str] = None
    is_favorite: Optional[bool] = None
    in_watchlist: Optional[bool] = None
    in_pending: Optional[bool] = None
    custom_notes: Optional[str] = None
    mark_manual_override: bool = True


class RatingReviewRequest(BaseModel):
    rating: Optional[float] = Field(None, ge=0.0, le=10.0)
    review_text: Optional[str] = None
    private_notes: Optional[str] = None
    is_spoiler: bool = False


class RelationshipCreateRequest(BaseModel):
    source_title_id: int
    target_title_id: int
    relationship_type: str
    franchise_name: Optional[str] = None
    release_order: Optional[int] = None
    chronological_order: Optional[int] = None
    franchise_order: Optional[int] = None
    provenance: str = "manual"
    confidence: float = 1.0


class WatchSessionCreateRequest(BaseModel):
    title_id: int
    watched_at: Optional[str] = None
    started_at: Optional[str] = None
    ended_at: Optional[str] = None
    actual_minutes_watched: Optional[int] = Field(None, ge=0)
    actual_seconds_watched: Optional[int] = Field(None, ge=0)
    episode_ids: List[int] = Field(default_factory=list)
    is_partial: bool = False
    complete_event: bool = False
    confirm_rewatch: bool = False
    is_historical_import: bool = False
    notes: Optional[str] = None
    source: str = "manual"


class RecommendationFeedbackRequest(BaseModel):
    title_id: Optional[int] = None
    external_tmdb_id: Optional[str] = None
    title_name: str = Field(..., min_length=1)
    feedback_type: str = Field(..., regex="^(like|dislike|not_interested|already_watched)$")


class WatchSessionUpdateRequest(BaseModel):
    watched_at: Optional[str] = None
    actual_minutes_watched: Optional[int] = Field(None, ge=0)
    actual_seconds_watched: Optional[int] = Field(None, ge=0)
    notes: Optional[str] = None
    is_partial: Optional[bool] = None


class NaturalWatchCommandRequest(BaseModel):
    command: str = Field(..., min_length=2)
    confirm_rewatch: bool = False


class EpisodeToggleRequest(BaseModel):
    watched: bool = True
    actual_minutes_watched: Optional[int] = None
    rewatch: bool = False
    notes: Optional[str] = None


class OneCommandImportRequest(BaseModel):
    query: str = Field(..., min_length=1)
    media_type: Optional[str] = None  # movie | series | anime | None
    selected_external_id: Optional[str] = None
    add_to_status: str = "plan_to_watch"
    in_watchlist: bool = False
    preview_only: bool = False


class BulkImportCommitRequest(BaseModel):
    job_id: int
    resolutions: Dict[str, Any] = Field(default_factory=dict)
    skip_duplicates: bool = True


class CustomListCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: Optional[str] = None


class CustomListItemRequest(BaseModel):
    title_id: int


class PDFExportRequest(BaseModel):
    report_type: str = "watched_movies"  # watched_movies, watched_series, complete_history, favorite_movies, favorite_series, detailed_history
    title: Optional[str] = None
    page_size: str = "A4"  # A4 or Letter
    year: Optional[int] = None
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    include_posters: bool = False
    include_ratings: bool = True
    include_reviews: bool = False
    include_private_notes: bool = False
    include_episode_details: bool = False


class AgentChatRequest(BaseModel):
    message: str = Field(..., min_length=1)
    conversation_id: Optional[int] = None
    voice_input: bool = False


class AgentConfirmationRequest(BaseModel):
    confirmation_token: str
    approved: bool


class ExplicitRefreshRequest(BaseModel):
    title_id: Optional[int] = None
    check_type: str = "metadata"  # metadata | new_seasons | streaming | upcoming_directors
    region: str = "IN"
