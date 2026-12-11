"use client";
import React from "react";
import { Check, Clock, Edit3, Film, Heart, ListPlus, Activity, Star, Trash2 } from "lucide-react";
import { ActionButton } from "./ActionButton";
import { DetailsPanel } from "./DetailsPanel";
import { GenreTag } from "./GenreTag";
import { StatusBadge } from "./StatusBadge";

interface MovieDetailHeaderProps {
  movie: any;
  onMarkWatched: () => void;
  onToggleFavorite: () => void;
  onOpenLists: () => void;
  onOpenActivity: () => void;
  onOpenEdit: () => void;
  onDelete: () => void;
  onTrackPartial: () => void;
}

export function MovieDetailHeader({
  movie,
  onMarkWatched,
  onToggleFavorite,
  onOpenLists,
  onOpenActivity,
  onOpenEdit,
  onDelete,
  onTrackPartial
}: MovieDetailHeaderProps) {
  return (
    <div className="grid grid-cols-1 md:grid-cols-[220px_1fr] gap-5">
      {/* LEFT COLUMN: Large Poster + Details Panel */}
      <div className="space-y-3">
        <div className="aspect-[2/3] rounded overflow-hidden bg-[#171a1d] border border-[#32373d] flex items-center justify-center">
          {movie.poster_url ? (
            <img src={movie.poster_url} alt={movie.title} className="w-full h-full object-cover" />
          ) : (
            <Film className="w-12 h-12 text-[#6b7280]" />
          )}
        </div>
        <DetailsPanel
          title="Movie Details"
          rows={[
            { label: "Release Date", value: movie.release_date || movie.release_year },
            { label: "Official Runtime", value: movie.official_runtime_minutes ? `${movie.official_runtime_minutes} min` : "Unknown" },
            { label: "Actual Watched", value: `${movie.viewing_summary?.actual_viewing_minutes || 0} min` },
            { label: "Sessions", value: movie.viewing_summary?.total_sessions || 0 },
            { label: "Rewatches", value: movie.viewing_summary?.rewatch_count || 0 },
            { label: "Language", value: movie.original_language || (movie.languages || [])[0] || "—" },
            { label: "Confidence", value: `${Math.round((movie.source_confidence || 1) * 100)}%` }
          ]}
        />
      </div>

      {/* RIGHT COLUMN: Metadata + Yamtrack Action Bar */}
      <div className="space-y-3">
        <div className="flex items-start justify-between gap-3 flex-wrap">
          <div>
            <h1 className="text-xl font-semibold text-white">
              {movie.title}{" "}
              {movie.release_year && <span className="text-[#9ca3af] font-normal">({movie.release_year})</span>}
            </h1>
            {movie.original_title && movie.original_title !== movie.title && (
              <p className="text-xs text-[#9ca3af]">{movie.original_title}</p>
            )}
          </div>
          <div className="flex items-center gap-2">
            <StatusBadge status={movie.status} />
            {movie.user_rating != null && (
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-[#171a1d] border border-[#32373d] text-xs text-[#facc15]">
                <Star className="w-3.5 h-3.5 fill-current" /> {movie.user_rating}/10
              </span>
            )}
          </div>
        </div>

        <div className="flex flex-wrap gap-1.5">
          {(movie.genres || []).map((g: any) => (
            <GenreTag key={g.name} name={g.name} colorHex={g.color_hex} />
          ))}
        </div>

        {movie.overview && (
          <p className="text-xs text-[#d1d5db] leading-relaxed bg-[#262a2e] border border-[#32373d] rounded p-3">
            {movie.overview}
          </p>
        )}

        <div className="flex flex-wrap items-center gap-2 pt-1">
          <ActionButton variant="green" onClick={onMarkWatched}>
            <Check className="w-3.5 h-3.5" /> Mark Watched
          </ActionButton>
          <ActionButton variant="purple" onClick={onTrackPartial}>
            <Clock className="w-3.5 h-3.5" /> Track Session
          </ActionButton>
          <ActionButton variant="orange" onClick={onOpenLists}>
            <ListPlus className="w-3.5 h-3.5" /> Lists
          </ActionButton>
          <ActionButton variant="neutral" onClick={onOpenActivity}>
            <Activity className="w-3.5 h-3.5" /> Activity
          </ActionButton>
          <ActionButton variant="neutral" onClick={onToggleFavorite}>
            <Heart className={`w-3.5 h-3.5 ${movie.is_favorite ? "fill-[#ef4444] text-[#ef4444]" : ""}`} />
            {movie.is_favorite ? "Favorited" : "Add to Favorites"}
          </ActionButton>
          <ActionButton variant="neutral" onClick={onOpenEdit}>
            <Edit3 className="w-3.5 h-3.5" /> Edit
          </ActionButton>
          <ActionButton variant="danger" onClick={onDelete}>
            <Trash2 className="w-3.5 h-3.5" /> Delete
          </ActionButton>
        </div>

        {(movie.directors?.length > 0 || movie.cast?.length > 0) && (
          <div className="bg-[#262a2e] border border-[#32373d] rounded p-3 space-y-1.5 text-xs">
            {movie.directors?.length > 0 && (
              <div>
                <span className="text-[#9ca3af]">Director: </span>
                <span className="text-[#e5e7eb] font-medium">{movie.directors.join(", ")}</span>
              </div>
            )}
            {movie.cast?.length > 0 && (
              <div>
                <span className="text-[#9ca3af]">Cast: </span>
                <span className="text-[#d1d5db]">
                  {movie.cast.slice(0, 8).map((c: any) => c.name).join(", ")}
                </span>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
