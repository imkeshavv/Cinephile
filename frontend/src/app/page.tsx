"use client";
import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Bot, Clock, Film, PlayCircle, Shield, Tv, UserCheck } from "lucide-react";
import { api, getStoredSession } from "@/lib/api";
import { PosterCard } from "@/components/PosterCard";
import { RecommendationCard } from "@/components/RecommendationCard";
import { StatisticsPanel } from "@/components/StatisticsPanel";
import { TimeDisplay } from "@/components/TimeDisplay";
import { ViewingHistoryItem } from "@/components/ViewingHistoryItem";

export default function DashboardPage() {
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const session = getStoredSession();
  const isGuest = session?.role === "guest";
  const isAdmin = session?.role === "admin";
  const hasOrbitAccess =
    isAdmin ||
    (session?.role === "user" && Boolean(session?.ai_access) && (session?.subscription_status === "active" || session?.subscription_status === "cancelled"));

  useEffect(() => {
    api.getDashboard().then(setData).catch((e) => setError(e.message));
  }, []);

  if (error) {
    return (
      <div className="orbit-glass rounded-xl p-4 text-xs text-rose-300">
        Unable to reach ORBIT backend ({api.baseUrl}): {error}
      </div>
    );
  }
  if (!data) {
    return (
      <div className="space-y-4 animate-pulse">
        <div className="h-16 rounded-xl bg-slate-800/60 border border-slate-700/40" />
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <div className="h-24 rounded-xl bg-slate-800/50" />
          <div className="h-24 rounded-xl bg-slate-800/50" />
          <div className="h-24 rounded-xl bg-slate-800/50" />
          <div className="h-24 rounded-xl bg-slate-800/50" />
        </div>
        <div className="h-48 rounded-xl bg-slate-800/40" />
      </div>
    );
  }

  const k = data.kpis || {};
  const wt = data.watching_time || {
    movies: { first_watch_seconds: 0, rewatch_seconds: 0, total_seconds: 0 },
    series_and_tv: { first_watch_seconds: 0, rewatch_seconds: 0, total_seconds: 0 },
    overall: { movie_total_seconds: 0, series_tv_total_seconds: 0, overall_entertainment_seconds: 0 },
  };

  return (
    <div className="space-y-5">
      {/* Futuristic ORBIT Header */}
      <div className="orbit-glass orbit-glow rounded-xl px-4 py-3.5 flex items-center justify-between flex-wrap gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-base font-bold tracking-wide text-white">
              {isGuest ? `Welcome, ${session?.display_name || "Guest"}` : `Welcome back, ${session?.display_name || "User"}`}
            </h1>
            <span
              className={`text-[10px] px-2 py-0.5 rounded-full border inline-flex items-center gap-1 ${
                isGuest
                  ? "bg-blue-500/15 text-blue-300 border-blue-400/30"
                  : isAdmin
                  ? "bg-cyan-500/15 text-cyan-300 border-cyan-400/30"
                  : "bg-slate-700/40 text-slate-300 border-slate-500/30"
              }`}
            >
              {isGuest ? <UserCheck className="w-3 h-3" /> : <Shield className="w-3 h-3" />}
              {isGuest ? "GUEST READ-ONLY" : isAdmin ? "ADMIN HUD" : hasOrbitAccess ? "ORBIT PRO" : "FREE ACCOUNT"}
            </span>
          </div>
          <p className="text-xs text-slate-400 mt-0.5">
            {isGuest
              ? "Public entertainment archive, watching-time telemetry, and analytics."
              : hasOrbitAccess
              ? "ORBIT personal cinema intelligence, watching-time engine, and command center."
              : "Your personal cinema library, watching-time engine, and analytics."}
          </p>
        </div>

        {hasOrbitAccess && (
          <Link
            href="/agent"
            className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg bg-cyan-500/10 border border-cyan-400/30 text-xs hover:bg-cyan-500/20 transition-colors"
          >
            <Bot className="w-3.5 h-3.5 text-cyan-300" />
            <span className="text-slate-200">ORBIT AI:</span>
            <span className="text-emerald-300 font-semibold">{data.agent_status?.status || "online"}</span>
          </Link>
        )}
      </div>

      {/* KPI Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        {[
          { label: "Movies Watched", val: k.total_movies_watched ?? 0, icon: Film },
          { label: "Series & TV Watched", val: k.total_series_watched ?? 0, icon: Tv },
          { label: "Episodes Watched", val: k.total_episodes_watched ?? 0, icon: PlayCircle },
        ].map((stat) => {
          const Icon = stat.icon;
          return (
            <div key={stat.label} className="orbit-glass rounded-xl p-3.5 flex items-center justify-between">
              <div>
                <div className="text-[11px] text-slate-400">{stat.label}</div>
                <div className="text-lg font-bold text-white mt-0.5">{stat.val}</div>
              </div>
              <Icon className="w-4 h-4 text-cyan-400" />
            </div>
          );
        })}
        <div className="orbit-glass rounded-xl p-3.5 flex items-center justify-between">
          <div>
            <div className="text-[11px] text-slate-400">Overall Entertainment Time</div>
            <div className="mt-1">
              <TimeDisplay seconds={wt.overall?.overall_entertainment_seconds ?? 0} className="text-sm font-bold" />
            </div>
          </div>
          <Clock className="w-4 h-4 text-cyan-400" />
        </div>
      </div>

      {/* Centralized Watching-Time Telemetry (Click any time to cycle s / m / h / d) */}
      <section className="orbit-glass rounded-xl p-4 space-y-3">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-cyan-300">
            Watching-Time Engine
          </h2>
          <span className="text-[11px] text-slate-400">Click any duration to cycle Hours → Days → Seconds → Minutes</span>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
          <div className="rounded-lg bg-slate-950/60 border border-cyan-500/15 p-3 space-y-1.5">
            <div className="font-semibold text-white">Movies</div>
            <div className="flex justify-between items-center"><span className="text-slate-400">First-watch</span><TimeDisplay seconds={wt.movies?.first_watch_seconds ?? 0} /></div>
            <div className="flex justify-between items-center"><span className="text-slate-400">Rewatch</span><TimeDisplay seconds={wt.movies?.rewatch_seconds ?? 0} /></div>
            <div className="flex justify-between items-center border-t border-slate-800 pt-1"><span className="text-slate-200">Total Movie Time</span><TimeDisplay seconds={wt.movies?.total_seconds ?? 0} /></div>
          </div>
          <div className="rounded-lg bg-slate-950/60 border border-cyan-500/15 p-3 space-y-1.5">
            <div className="font-semibold text-white">Web Series + TV</div>
            <div className="flex justify-between items-center"><span className="text-slate-400">First-watch</span><TimeDisplay seconds={wt.series_and_tv?.first_watch_seconds ?? 0} /></div>
            <div className="flex justify-between items-center"><span className="text-slate-400">Rewatch</span><TimeDisplay seconds={wt.series_and_tv?.rewatch_seconds ?? 0} /></div>
            <div className="flex justify-between items-center border-t border-slate-800 pt-1"><span className="text-slate-200">Total Series & TV</span><TimeDisplay seconds={wt.series_and_tv?.total_seconds ?? 0} /></div>
          </div>
          <div className="rounded-lg bg-slate-950/60 border border-blue-500/20 p-3 space-y-1.5">
            <div className="font-semibold text-white">Overall Summary</div>
            <div className="flex justify-between items-center"><span className="text-slate-400">Movies</span><TimeDisplay seconds={wt.overall?.movie_total_seconds ?? 0} /></div>
            <div className="flex justify-between items-center"><span className="text-slate-400">Series + TV</span><TimeDisplay seconds={wt.overall?.series_tv_total_seconds ?? 0} /></div>
            <div className="flex justify-between items-center border-t border-slate-800 pt-1"><span className="text-cyan-200 font-medium">Grand Total</span><TimeDisplay seconds={wt.overall?.overall_entertainment_seconds ?? 0} /></div>
          </div>
        </div>
      </section>

      {/* Currently Watching (Admin only) */}
      {!isGuest && data.currently_watching?.length > 0 && (
        <section className="space-y-2">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">Currently Watching</h2>
            <Link href="/movies" className="text-[11px] text-cyan-300 hover:underline">View all</Link>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-6 gap-3">
            {data.currently_watching.slice(0, 6).map((item: any) => (
              <PosterCard key={item.id} item={item} />
            ))}
          </div>
        </section>
      )}

      {/* Recently Added */}
      <section className="space-y-2">
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            {isGuest ? "Watched & Archive Highlights" : "Recently Added"}
          </h2>
          <Link href="/movies" className="text-[11px] text-cyan-300 hover:underline">Open Library</Link>
        </div>
        {data.recently_added?.length > 0 ? (
          <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-6 gap-3">
            {data.recently_added.slice(0, 6).map((item: any) => (
              <PosterCard key={item.id} item={item} />
            ))}
          </div>
        ) : (
          <p className="text-xs text-slate-400 orbit-glass rounded-xl p-3">
            No titles in the archive yet.
          </p>
        )}
      </section>

      {/* Two-Column Analytics + Recently Watched */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <section className="space-y-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">Recently Watched</h2>
          <div className="space-y-2">
            {(data.recently_watched || []).slice(0, 5).map((s: any) => (
              <ViewingHistoryItem key={s.id} session={s} />
            ))}
            {(!data.recently_watched || data.recently_watched.length === 0) && (
              <p className="text-xs text-slate-400 orbit-glass rounded-xl p-3">
                No viewing sessions logged yet.
              </p>
            )}
          </div>
        </section>
        <section className="space-y-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">Public Analytics</h2>
          <StatisticsPanel
            title="Top Genres"
            items={(data.genre_distribution || []).slice(0, 6).map((g: any) => ({
              label: g.genre,
              value: g.watch_count ?? g.count ?? 0
            }))}
          />
        </section>
      </div>

      {/* Recommendations (Admin only) */}
      {!isGuest && data.recommendations?.length > 0 && (
        <section className="space-y-2">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">ORBIT Recommendations</h2>
            <Link href="/recommendations" className="text-[11px] text-cyan-300 hover:underline">Explore all</Link>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {data.recommendations.slice(0, 4).map((rec: any) => (
              <RecommendationCard key={rec.title_id} rec={rec} />
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
