"use client";
import React from "react";
import Link from "next/link";
import { Clock, Film, RotateCcw, Tv } from "lucide-react";
import { WatchSession } from "@/lib/types";

export function ViewingHistoryItem({ session }: { session: WatchSession }) {
  const href = session.media_type === "movie" ? `/movies/detail?id=${session.title_id}` : `/tv/detail?id=${session.title_id}`;
  return (
    <div className="flex items-center gap-3 bg-[#262a2e] border border-[#32373d] rounded p-2.5">
      <div className="w-10 h-14 shrink-0 rounded bg-[#171a1d] overflow-hidden flex items-center justify-center border border-[#32373d]">
        {session.poster_url ? (
          <img src={session.poster_url} alt={session.title || ""} className="w-full h-full object-cover" />
        ) : session.media_type === "movie" ? (
          <Film className="w-4 h-4 text-[#6b7280]" />
        ) : (
          <Tv className="w-4 h-4 text-[#6b7280]" />
        )}
      </div>
      <div className="flex-1 min-w-0 space-y-0.5">
        <div className="flex items-center gap-2 flex-wrap">
          <Link href={href} className="text-xs font-semibold text-[#e5e7eb] hover:text-[#a78bfa] truncate">
            {session.title || `Title #${session.title_id}`}
          </Link>
          {session.is_rewatch && (
            <span className="inline-flex items-center gap-1 text-[10px] px-1.5 py-0.5 rounded bg-[#ea580c]/20 text-[#fdba74] border border-[#ea580c]/40">
              <RotateCcw className="w-2.5 h-2.5" /> Rewatch #{session.rewatch_number || 1}
            </span>
          )}
          {session.is_partial && (
            <span className="text-[10px] px-1.5 py-0.5 rounded bg-[#7c3aed]/20 text-[#c4b5fd]">
              Partial ({session.completion_percentage}%)
            </span>
          )}
        </div>
        <div className="flex items-center gap-3 text-[11px] text-[#9ca3af] flex-wrap">
          <span>{session.watched_at.slice(0, 10)}</span>
          <span className="inline-flex items-center gap-1">
            <Clock className="w-3 h-3" /> {session.actual_minutes_watched} min actual
          </span>
          {session.episodes_watched_count > 0 && (
            <span>{session.episodes_watched_count} ep(s) in 1 session</span>
          )}
          {session.notes && <span className="truncate max-w-xs text-[#6b7280]">{session.notes}</span>}
        </div>
      </div>
    </div>
  );
}
