"use client";
import React, { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { api } from "@/lib/api";
import { Episode } from "@/lib/types";
import { EpisodeRow } from "@/components/EpisodeRow";
import { SeriesDetailHeader } from "@/components/SeriesDetailHeader";

export default function SeriesDetailPage() {
  const searchParams = useSearchParams();
  const id = searchParams.get("id");
  const [series, setSeries] = useState<any>(null);
  const [selectedSeason, setSelectedSeason] = useState(1);
  const [epFilter, setEpFilter] = useState<"all" | "watched" | "unwatched">("all");

  const load = async () => {
    const res = await api.getTitle(String(id));
    setSeries(res);
    if (res.seasons?.length > 0 && !res.seasons.some((s: any) => s.season_number === selectedSeason)) {
      setSelectedSeason(res.seasons[0].season_number);
    }
  };

  useEffect(() => {
    if (id) load();
  }, [id]);

  if (!series) return <div className="text-xs text-[#9ca3af]">Loading TV series details...</div>;

  const activeSeason = (series.seasons || []).find((s: any) => s.season_number === selectedSeason);
  const episodes: Episode[] = (activeSeason?.episodes || []).filter((ep: Episode) => {
    if (epFilter === "watched") return ep.watched;
    if (epFilter === "unwatched") return !ep.watched;
    return true;
  });

  return (
    <div className="space-y-5">
      <SeriesDetailHeader
        series={series}
        selectedSeason={selectedSeason}
        onSelectSeason={setSelectedSeason}
        onMarkSeasonWatched={async (snum) => {
          await api.markSeasonWatched(series.id, snum);
          await load();
        }}
        onOpenLists={() => {}}
        onOpenActivity={() => {}}
      />

      {/* EPISODES SECTION (Exact horizontal Yamtrack episode rows) */}
      <section className="space-y-2.5">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-[#9ca3af]">
            Episodes — Season {selectedSeason}
          </h2>
          <div className="flex items-center gap-1">
            {(["all", "unwatched", "watched"] as const).map((f) => (
              <button
                key={f}
                onClick={() => setEpFilter(f)}
                className={`px-2 py-0.5 rounded text-[11px] capitalize border ${
                  epFilter === f
                    ? "bg-[#7c3aed] border-[#7c3aed] text-white"
                    : "bg-[#262a2e] border-[#32373d] text-[#9ca3af]"
                }`}
              >
                {f}
              </button>
            ))}
          </div>
        </div>

        <div className="space-y-2">
          {episodes.map((ep) => (
            <EpisodeRow
              key={ep.id}
              episode={ep}
              onToggleWatched={async (e) => {
                await api.toggleEpisode(e.id, { watched: !e.watched });
                await load();
              }}
              onRewatch={async (e) => {
                await api.toggleEpisode(e.id, { watched: true, rewatch: true });
                await load();
              }}
              onAddNote={async (e) => {
                const note = window.prompt("Episode note:", e.user_notes || "");
                if (note !== null) {
                  await api.toggleEpisode(e.id, { watched: e.watched, notes: note });
                  await load();
                }
              }}
            />
          ))}
          {episodes.length === 0 && (
            <p className="text-xs text-[#9ca3af] bg-[#262a2e] border border-[#32373d] rounded p-3">
              No episodes in this view.
            </p>
          )}
        </div>
      </section>
    </div>
  );
}
