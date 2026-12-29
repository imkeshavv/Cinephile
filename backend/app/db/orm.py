"""SQLAlchemy 2.x ORM models and session factory for ORBIT (Cinephile AI OS)."""
from __future__ import annotations

from sqlalchemy import (
    Boolean,
    Column,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
)
from sqlalchemy.orm import DeclarativeBase, relationship, sessionmaker


class Base(DeclarativeBase):
    pass


class UserORM(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String, nullable=False, unique=True)
    display_name = Column(String, nullable=False)
    email = Column(String)
    region = Column(String, nullable=False, default="IN")
    preferred_language = Column(String, nullable=False, default="en")
    theme = Column(String, nullable=False, default="dark")
    role = Column(String, nullable=False, default="user")
    password_hash = Column(Text)
    is_active = Column(Integer, nullable=False, default=1)
    is_email_verified = Column(Integer, nullable=False, default=1)
    email_verified_at = Column(String)
    subscription_status = Column(String, default="inactive")
    subscription_plan = Column(String)
    subscription_start_at = Column(String)
    subscription_expires_at = Column(String)
    subscription_cancelled_at = Column(String)
    payment_status = Column(String, default="unpaid")
    payment_reference = Column(String)
    created_at = Column(String)
    updated_at = Column(String)


class GuestSessionORM(Base):
    __tablename__ = "guest_sessions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    guest_name = Column(String, nullable=False)
    token_hash = Column(String, nullable=False, unique=True)
    created_at = Column(String)
    expires_at = Column(String, nullable=False)


class TitleORM(Base):
    __tablename__ = "titles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    media_type = Column(String, nullable=False)
    title = Column(String, nullable=False)
    original_title = Column(String)
    slug = Column(String, nullable=False, unique=True)
    release_date = Column(String)
    release_year = Column(Integer)
    finale_date = Column(String)
    series_status = Column(String)
    official_runtime_minutes = Column(Integer)
    official_runtime_seconds = Column(Integer)
    overview = Column(Text)
    tagline = Column(String)
    poster_url = Column(String)
    backdrop_url = Column(String)
    original_language = Column(String)
    languages_json = Column(Text, nullable=False, default="[]")
    countries_json = Column(Text, nullable=False, default="[]")
    production_companies_json = Column(Text, nullable=False, default="[]")
    budget = Column(Integer)
    box_office = Column(Integer)
    awards_json = Column(Text, nullable=False, default="[]")
    themes_json = Column(Text, nullable=False, default="[]")
    storytelling_tags_json = Column(Text, nullable=False, default="[]")
    external_rating = Column(Float)
    source_confidence = Column(Float, nullable=False, default=1.0)
    manual_overrides_json = Column(Text, nullable=False, default="{}")
    last_explicit_refresh_at = Column(String)
    created_at = Column(String)
    updated_at = Column(String)

    seasons = relationship("SeasonORM", back_populates="title_rel", cascade="all, delete-orphan")
    episodes = relationship("EpisodeORM", back_populates="title_rel", cascade="all, delete-orphan")


class SeasonORM(Base):
    __tablename__ = "seasons"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title_id = Column(Integer, ForeignKey("titles.id", ondelete="CASCADE"), nullable=False)
    season_number = Column(Integer, nullable=False)
    name = Column(String)
    overview = Column(Text)
    air_date = Column(String)
    poster_url = Column(String)
    episode_count = Column(Integer, nullable=False, default=0)
    watch_status = Column(String, nullable=False, default="plan_to_watch")

    title_rel = relationship("TitleORM", back_populates="seasons")
    episodes = relationship("EpisodeORM", back_populates="season_rel", cascade="all, delete-orphan")


class EpisodeORM(Base):
    __tablename__ = "episodes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title_id = Column(Integer, ForeignKey("titles.id", ondelete="CASCADE"), nullable=False)
    season_id = Column(Integer, ForeignKey("seasons.id", ondelete="CASCADE"), nullable=False)
    season_number = Column(Integer, nullable=False)
    episode_number = Column(Integer, nullable=False)
    name = Column(String, nullable=False)
    overview = Column(Text)
    air_date = Column(String)
    runtime_minutes = Column(Integer)
    runtime_seconds = Column(Integer)
    still_url = Column(String)

    title_rel = relationship("TitleORM", back_populates="episodes")
    season_rel = relationship("SeasonORM", back_populates="episodes")


class LibraryItemORM(Base):
    __tablename__ = "library_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title_id = Column(Integer, ForeignKey("titles.id", ondelete="CASCADE"), nullable=False)
    status = Column(String, nullable=False, default="plan_to_watch")
    is_favorite = Column(Integer, nullable=False, default=0)
    in_watchlist = Column(Integer, nullable=False, default=0)
    in_pending = Column(Integer, nullable=False, default=0)
    custom_notes = Column(Text)
    added_at = Column(String)
    updated_at = Column(String)


class WatchSessionORM(Base):
    __tablename__ = "watch_sessions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title_id = Column(Integer, ForeignKey("titles.id", ondelete="CASCADE"), nullable=False)
    viewing_event_id = Column(Integer, ForeignKey("viewing_events.id", ondelete="SET NULL"))
    watched_at = Column(String, nullable=False)
    started_at = Column(String)
    ended_at = Column(String)
    actual_minutes_watched = Column(Integer, nullable=False, default=0)
    actual_seconds_watched = Column(Integer, nullable=False, default=0)
    episode_ids_json = Column(Text, nullable=False, default="[]")
    episodes_watched_count = Column(Integer, nullable=False, default=0)
    completion_percentage = Column(Float, nullable=False, default=0.0)
    is_partial = Column(Integer, nullable=False, default=0)
    is_historical_import = Column(Integer, nullable=False, default=0)
    notes = Column(Text)
    source = Column(String, nullable=False, default="manual")
    dedupe_hash = Column(String)
    created_at = Column(String)


class RecommendationFeedbackORM(Base):
    __tablename__ = "recommendation_feedback"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title_id = Column(Integer, ForeignKey("titles.id", ondelete="CASCADE"))
    external_tmdb_id = Column(String)
    title_name = Column(String, nullable=False)
    feedback_type = Column(String, nullable=False)
    created_at = Column(String)


class AuditLogORM(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    actor_role = Column(String, nullable=False)
    actor_name = Column(String, nullable=False)
    event_type = Column(String, nullable=False)
    resource_type = Column(String)
    resource_id = Column(String)
    details_json = Column(Text, nullable=False, default="{}")
    ip_address = Column(String)
    created_at = Column(String)


def create_sqlalchemy_engine(database_url: str):
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    return create_engine(database_url, connect_args=connect_args, future=True)


def create_session_factory(database_url: str):
    engine = create_sqlalchemy_engine(database_url)
    return engine, sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
