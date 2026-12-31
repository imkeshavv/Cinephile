"use client";
import React, { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { StatisticsPanel } from "@/components/StatisticsPanel";

export default function StatisticsPage() {
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api.getAnalytics().then(setData).catch((e) => setError(e instanceof Error ? e.message : "Failed to load analytics."));
  }, []);

  if (error) return <div className="text-xs text-rose-400">{error}</div>;
  if (!data) {
    return (
      <div className="space-y-4 animate-pulse">
        <div className="h-6 w-40 rounded bg-slate-800/60" />
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <div className="h-16 rounded bg-slate-800/50" />
          <div className="h-16 rounded bg-slate-800/50" />
          <div className="h-16 rounded bg-slate-800/50" />
          <div className="h-16 rounded bg-slate-800/50" />
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="h-44 rounded bg-slate-800/40" />
          <div className="h-44 rounded bg-slate-800/40" />
        </div>
      </div>
    );
  }
  const k = data.kpis;
  return (
    <div className="space-y-4">
      <h1 className="text-base font-semibold text-white">Cinema Analytics</h1>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {[
          { label: "Total Movies Watched", val: k.total_movies_watched },
          { label: "Total Series Watched", val: k.total_series_watched },
          { label: "Total Episodes Watched", val: k.total_episodes_watched },
          { label: "Total Actual Hours", val: `${k.total_actual_viewing_hours}h` },
          { label: "Total Viewing Sessions", val: k.total_viewing_sessions },
          { label: "Total Rewatches", val: k.total_rewatches },
          { label: "Longest Streak", val: `${k.longest_watch_streak_days}d` },
          { label: "Current Streak", val: `${k.current_watch_streak_days}d` }
        ].map((item) => (
          <div key={item.label} className="bg-[#262a2e] border border-[#32373d] rounded p-3">
            <div className="text-[11px] text-[#9ca3af]">{item.label}</div>
            <div className="text-base font-semibold text-white">{item.val}</div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <StatisticsPanel
          title="Most-Watched Genres"
          items={(data.most_watched_genres || []).map((g: any) => ({ label: g.genre, value: g.count }))}
        />
        <StatisticsPanel
          title="Highest-Rated Genres"
          items={(data.highest_rated_genres || []).map((g: any) => ({ label: g.genre, value: g.avg_rating, suffix: "/10" }))}
        />
        <StatisticsPanel
          title="Monthly Viewing Hours"
          items={(data.monthly_activity || []).map((m: any) => ({ label: m.month, value: m.hours, suffix: "h" }))}
        />
        <StatisticsPanel
          title="Decade Distribution"
          items={(data.decade_distribution || []).map((d: any) => ({ label: d.decade, value: d.count }))}
        />
        <StatisticsPanel
          title="Favorite Directors"
          items={(data.top_directors || []).map((d: any) => ({ label: d.name, value: d.count }))}
        />
        <StatisticsPanel
          title="Rating Distribution"
          items={(data.rating_distribution || []).map((r: any) => ({ label: `${r.rating}/10`, value: r.count }))}
        />
      </div>
    </div>
  );
}
