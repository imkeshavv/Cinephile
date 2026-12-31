"use client";
import React, { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { StatisticsPanel } from "@/components/StatisticsPanel";

export default function CinemaDnaPage() {
  const [dna, setDna] = useState<any>(null);
  useEffect(() => {
    api.getCinemaDna().then(setDna);
  }, []);

  if (!dna) {
    return (
      <div className="space-y-4 animate-pulse">
        <div className="h-10 w-64 rounded bg-slate-800/60" />
        <div className="h-24 rounded bg-slate-800/50" />
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <div className="h-20 rounded bg-slate-800/40" />
          <div className="h-20 rounded bg-slate-800/40" />
          <div className="h-20 rounded bg-slate-800/40" />
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-base font-semibold text-white">Cinema DNA — Taste Intelligence</h1>
        <p className="text-xs text-[#9ca3af]">
          Generated exclusively from {dna.based_on_watched_count} completed watched title(s). Unwatched imports are excluded.
        </p>
      </div>

      <div className="bg-[#262a2e] border border-[#32373d] rounded p-3 space-y-1.5 text-xs">
        <h2 className="font-semibold text-white">Why Cinephile OS Sees This Profile</h2>
        {(dna.why_this_profile || []).map((line: string, i: number) => (
          <p key={i} className="text-[#d1d5db]">• {line}</p>
        ))}
        <p className="text-[#9ca3af] pt-1">
          Preferred Movie Runtime: <strong className="text-white">{dna.preferred_runtime?.bucket}</strong>
          {dna.preferred_runtime?.average_movie_minutes ? ` (avg ${dna.preferred_runtime.average_movie_minutes}m)` : ""}
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
        <div className="bg-[#262a2e] border border-[#32373d] rounded p-3">
          <div className="text-[#4ade80] font-semibold mb-1">Strong Preferences</div>
          <p className="text-[#d1d5db]">{dna.preference_tiers?.strong_preferences?.join(", ") || "—"}</p>
        </div>
        <div className="bg-[#262a2e] border border-[#32373d] rounded p-3">
          <div className="text-[#fdba74] font-semibold mb-1">Experimental Viewing</div>
          <p className="text-[#d1d5db]">{dna.preference_tiers?.experimental_viewing?.join(", ") || "—"}</p>
        </div>
        <div className="bg-[#262a2e] border border-[#32373d] rounded p-3">
          <div className="text-[#9ca3af] font-semibold mb-1">Weak Preferences</div>
          <p className="text-[#d1d5db]">{dna.preference_tiers?.weak_preferences?.join(", ") || "—"}</p>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <StatisticsPanel
          title="Frequently Watched Genres"
          items={(dna.frequently_watched_genres || []).map((g: any) => ({ label: g.genre, value: g.watch_count }))}
        />
        <StatisticsPanel
          title="Highly Rated Genres"
          items={(dna.highly_rated_genres || []).map((g: any) => ({ label: g.genre, value: g.avg_rating, suffix: "/10" }))}
        />
        <StatisticsPanel
          title="Favorite Directors"
          items={(dna.favorite_directors || []).map((d: any) => ({ label: d.name, value: d.watched_count }))}
        />
        <StatisticsPanel
          title="Recurring Themes"
          items={(dna.themes || []).map((t: any) => ({ label: t.theme, value: t.count }))}
        />
      </div>
    </div>
  );
}
