"use client";
import React from "react";
import { Check, MessageSquarePlus, RotateCcw, Tv } from "lucide-react";
import { Episode } from "@/lib/types";

interface EpisodeRowProps {
  episode: Episode;
  onToggleWatched: (ep: Episode) => void;
  onRewatch: (ep: Episode) => void;
  onAddNote: (ep: Episode) => void;
}

export function EpisodeRow({ episode, onToggleWatched, onRewatch, onAddNote }: EpisodeRowProps) {
  const code = `S${String(episode.season_number).padStart(2, "0")}E${String(episode.episode_number).padStart(2, "0")}`;
  return (
    <div className="flex items-center gap-3 bg-[#262a2e] border border-[#32373d] rounded p-2.5 hover:bg-[#2b3035] transition-colors">
      {/* Left Episode Thumbnail */}
      <div className="w-28 h-16 shrink-0 rounded bg-[#171a1d] overflow-hidden flex items-center justify-center border border-[#32373d]">
        {episode.still_url ? (
          <img src={episode.still_url} alt={episode.name} className="w-full h-full object-cover" />
        ) : (
          <Tv className="w-5 h-5 text-[#6b7280]" />
        )}
      </div>

      {/* Center Episode Metadata */}
      <div className="flex-1 min-w-0 space-y-0.5">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="text-[11px] font-mono text-[#a78bfa] bg-[#171a1d] px-1.5 py-0.5 rounded">{code}</span>
          <span className="text-xs font-semibold text-[#e5e7eb] truncate">{episode.name}</span>
          {episode.runtime_minutes && (
            <span className="text-[11px] text-[#9ca3af]">{episode.runtime_minutes}m</span>
          )}
          {episode.air_date && <span className="text-[11px] text-[#9ca3af]">{episode.air_date}</span>}
        </div>
        {episode.overview && (
          <p className="text-[11px] text-[#9ca3af] line-clamp-2">{episode.overview}</p>
        )}
        <div className="flex items-center gap-3 text-[11px] text-[#9ca3af]">
          <span>
            Status:{" "}
            <strong className={episode.watched ? "text-[#4ade80]" : "text-[#9ca3af]"}>
              {episode.watched ? "Watched" : "Unwatched"}
            </strong>
          </span>
          {episode.last_watched_at && <span>Last watched: {episode.last_watched_at.slice(0, 10)}</span>}
          {episode.repeat_count > 0 && (
            <span className="text-[#fdba74]">Repeats: {episode.repeat_count}</span>
          )}
        </div>
      </div>

      {/* Right Small Circular Action Buttons (Yamtrack style) */}
      <div className="flex items-center gap-1.5 shrink-0">
        <button
          onClick={() => onToggleWatched(episode)}
          title={episode.watched ? "Mark unwatched" : "Mark watched"}
          className={`w-7 h-7 rounded-full flex items-center justify-center border transition-colors ${
            episode.watched
              ? "bg-[#16a34a] border-[#16a34a] text-white"
              : "bg-[#1c1f23] border-[#3d434a] text-[#9ca3af] hover:text-white hover:border-[#16a34a]"
          }`}
        >
          <Check className="w-3.5 h-3.5" />
        </button>
        <button
          onClick={() => onRewatch(episode)}
          title="Rewatch episode"
          className="w-7 h-7 rounded-full flex items-center justify-center bg-[#1c1f23] border border-[#3d434a] text-[#9ca3af] hover:text-[#fdba74] hover:border-[#ea580c] transition-colors"
        >
          <RotateCcw className="w-3.5 h-3.5" />
        </button>
        <button
          onClick={() => onAddNote(episode)}
          title="Add note"
          className="w-7 h-7 rounded-full flex items-center justify-center bg-[#1c1f23] border border-[#3d434a] text-[#9ca3af] hover:text-[#c4b5fd] hover:border-[#7c3aed] transition-colors"
        >
          <MessageSquarePlus className="w-3.5 h-3.5" />
        </button>
      </div>
    </div>
  );
}
