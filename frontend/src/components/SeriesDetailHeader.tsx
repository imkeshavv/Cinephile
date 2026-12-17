"use client";
import React from "react";
import { Activity, CheckCheck, Edit3, ListPlus, Play, Trash2, Tv } from "lucide-react";
import { ActionButton } from "./ActionButton";
import { DetailsPanel } from "./DetailsPanel";
import { GenreTag } from "./GenreTag";
import { StatusBadge } from "./StatusBadge";

interface SeriesDetailHeaderProps {
  series: any;
  selectedSeason: number;
  onSelectSeason: (seasonNum: number) => void;
  onMarkSeasonWatched: (seasonNum: number) => void;
  onOpenLists: () => void;
  onOpenActivity: () => void;
  onOpenEdit: () => void;
  onDelete: () => void;
}

export function SeriesDetailHeader({
  series,
  selectedSeason,
  onSelectSeason,
  onMarkSeasonWatched,
  onOpenLists,
  onOpenActivity,
  onOpenEdit,
  onDelete
}: SeriesDetailHeaderProps) {
  const rt = series.runtime_analysis || {};
  const seasons = series.seasons || [];

  return (
    <div className="grid grid-cols-1 md:grid-cols-[220px_1fr] gap-5">
      {/* LEFT COLUMN: Series Poster + Details Panel (Exact Yamtrack layout) */}
      <div className="space-y-3">
        <div className="aspect-[2/3] rounded overflow-hidden bg-[#171a1d] border border-[#32373d] flex items-center justify-center">
          {series.poster_url ? (
            <img src={series.poster_url} alt={series.title} className="w-full h-full object-cover" />
          ) : (
            <Tv className="w-12 h-12 text-[#6b7280]" />
          )}
        </div>
        <DetailsPanel
          title="Series Details"
          rows={[
            { label: "First Air Date", value: series.release_date || series.release_year || "Unknown" },
            { label: "Last Air Date", value: series.finale_date || "Ongoing / —" },
            { label: "Episodes", value: `${rt.episodes_watched ?? 0} / ${rt.total_episodes ?? 0}` },
            {
              label: "Official Runtime",
              value:
                rt.total_official_runtime_minutes != null
                  ? `${rt.total_official_runtime_minutes} min`
                  : "Unknown",
            },
            {
              label: "Remaining",
              value:
                rt.remaining_unwatched_exact_minutes != null
                  ? `${rt.remaining_unwatched_exact_minutes} min`
                  : "Unknown",
            },
            { label: "Actual Watched", value: (rt.viewing_session_count ?? 0) > 0 ? `${rt.actual_viewing_minutes ?? 0} min` : "No recorded activity" },
            { label: "Sessions", value: (rt.viewing_session_count ?? 0) > 0 ? rt.viewing_session_count : "No recorded activity" },
            { label: "Series Status", value: series.series_status || "Unknown" },
            { label: "Library Status", value: series.status || "Unknown" },
          ]}
        />
      </div>

      {/* RIGHT COLUMN: Title, Season Selector, Overview, Genres, Action Buttons */}
      <div className="space-y-3">
        <div className="flex items-start justify-between gap-3 flex-wrap">
          <div>
            <h1 className="text-xl font-semibold text-white">{series.title}</h1>
            {series.original_title && series.original_title !== series.title && (
              <p className="text-xs text-[#9ca3af]">{series.original_title}</p>
            )}
          </div>
          <StatusBadge status={series.status} />
        </div>

        {/* Complete Season Selector (displays all seasons + status + specials) */}
        {seasons.length > 0 && (
          <div className="space-y-1.5">
            <div className="text-[11px] text-slate-400">
              All Seasons ({seasons.filter((s: any) => s.season_number > 0).length} regular{seasons.some((s: any) => s.season_number === 0) ? " + Specials" : ""})
            </div>
            <div className="flex items-center gap-1.5 flex-wrap">
              {seasons.map((s: any) => {
                const ws = s.watch_status || "plan_to_watch";
                const wsBadge =
                  ws === "watched"
                    ? "text-emerald-300"
                    : ws === "pending"
                    ? "text-amber-300"
                    : ws === "upcoming"
                    ? "text-slate-400"
                    : "text-cyan-300";
                return (
                  <button
                    key={s.season_number}
                    onClick={() => onSelectSeason(s.season_number)}
                    className={`px-2.5 py-1 rounded-lg text-xs font-medium border transition-colors ${
                      selectedSeason === s.season_number
                        ? "bg-cyan-500/20 border-cyan-400 text-white"
                        : "bg-[#171a1d] border-[#32373d] text-[#d1d5db] hover:border-cyan-500/40"
                    }`}
                  >
                    <span>{s.season_number === 0 ? "Specials" : s.name || `Season ${s.season_number}`}</span>{" "}
                    <span className="text-[10px] text-slate-400">({s.watched_count}/{s.episodes?.length || 0})</span>{" "}
                    <span className={`text-[10px] uppercase ${wsBadge}`}>{ws}</span>
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {series.overview && (
          <p className="text-xs text-[#d1d5db] leading-relaxed bg-[#262a2e] border border-[#32373d] rounded p-3">
            {series.overview}
          </p>
        )}

        <div className="flex flex-wrap gap-1.5">
          {(series.genres || []).map((g: any) => (
            <GenreTag key={g.name} name={g.name} colorHex={g.color_hex} />
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2 pt-1">
          <ActionButton variant="green" onClick={() => onMarkSeasonWatched(selectedSeason)}>
            <CheckCheck className="w-3.5 h-3.5" /> Track Season {selectedSeason}
          </ActionButton>
          <ActionButton variant="purple" onClick={onOpenLists}>
            <ListPlus className="w-3.5 h-3.5" /> Lists
          </ActionButton>
          <ActionButton variant="orange" onClick={onOpenActivity}>
            <Activity className="w-3.5 h-3.5" /> Activity
          </ActionButton>
          <ActionButton variant="neutral" onClick={onOpenEdit}>
            <Edit3 className="w-3.5 h-3.5" /> Edit
          </ActionButton>
          <ActionButton variant="danger" onClick={onDelete}>
            <Trash2 className="w-3.5 h-3.5" /> Delete
          </ActionButton>
        </div>

        {/* Completion Progress Bar */}
        <div className="bg-[#262a2e] border border-[#32373d] rounded p-3 space-y-1.5">
          <div className="flex justify-between text-xs">
            <span className="text-[#9ca3af] flex items-center gap-1.5">
              <Play className="w-3.5 h-3.5 text-[#7c3aed]" /> Series Progress
            </span>
            <span className="text-[#e5e7eb] font-medium">
              {rt.total_episodes ? Math.round(((rt.episodes_watched || 0) / rt.total_episodes) * 100) : 0}%
              {" "}({rt.episodes_remaining ?? 0} eps remaining)
            </span>
          </div>
          <div className="h-1.5 bg-[#171a1d] rounded overflow-hidden">
            <div
              className="h-full bg-[#16a34a]"
              style={{
                width: `${rt.total_episodes ? Math.min(100, ((rt.episodes_watched || 0) / rt.total_episodes) * 100) : 0}%`
              }}
            />
          </div>
        </div>
      </div>
    </div>
  );
}
