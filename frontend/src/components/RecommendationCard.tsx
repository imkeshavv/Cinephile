"use client";
import React from "react";
import Link from "next/link";
import { Film, Sparkles } from "lucide-react";
import { RecommendationItem } from "@/lib/types";
import { StatusBadge } from "./StatusBadge";

export function RecommendationCard({ rec }: { rec: RecommendationItem }) {
  const href = rec.media_type === "movie" ? `/movies/detail?id=${rec.title_id}` : `/tv/detail?id=${rec.title_id}`;
  return (
    <div className="flex gap-3 bg-[#262a2e] border border-[#32373d] rounded p-3">
      <div className="w-16 h-24 shrink-0 rounded bg-[#171a1d] overflow-hidden flex items-center justify-center border border-[#32373d]">
        {rec.poster_url ? (
          <img src={rec.poster_url} alt={rec.title} className="w-full h-full object-cover" />
        ) : (
          <Film className="w-5 h-5 text-[#6b7280]" />
        )}
      </div>
      <div className="flex-1 min-w-0 space-y-1">
        <div className="flex items-center justify-between gap-2">
          <Link href={href} className="text-xs font-semibold text-white hover:text-[#a78bfa] truncate">
            {rec.title} {rec.release_year ? `(${rec.release_year})` : ""}
          </Link>
          <span className="shrink-0 inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-[#7c3aed]/20 text-[#c4b5fd] text-[11px] font-semibold">
            <Sparkles className="w-3 h-3" /> {rec.match_score}% match
          </span>
        </div>
        <div className="flex items-center gap-2 text-[11px] text-[#9ca3af] flex-wrap">
          <span className="text-[#fdba74] font-medium">{rec.category}</span>
          {rec.runtime_minutes && <span>• {rec.runtime_minutes}m</span>}
          {rec.genres?.length > 0 && <span>• {rec.genres.slice(0, 3).join(", ")}</span>}
          <StatusBadge status={rec.watch_status} />
        </div>
        <p className="text-[11px] text-[#d1d5db]">{rec.explanation}</p>
        {rec.similar_watched_titles?.length > 0 && (
          <p className="text-[10px] text-[#9ca3af]">
            Based on watched: {rec.similar_watched_titles.join(", ")}
          </p>
        )}
      </div>
    </div>
  );
}
