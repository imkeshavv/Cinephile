"use client";
import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { api } from "@/lib/api";
import { Episode } from "@/lib/types";
import { ActionButton } from "@/components/ActionButton";
import { EpisodeRow } from "@/components/EpisodeRow";
import { Modal } from "@/components/Modal";
import { SeriesDetailHeader } from "@/components/SeriesDetailHeader";

export default function SeriesDetailPage({ idProp }: { idProp?: string }) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const id = idProp || searchParams.get("id");
  const [series, setSeries] = useState<any>(null);
  const [notFoundError, setNotFoundError] = useState<string | null>(null);
  const [selectedSeason, setSelectedSeason] = useState(1);
  const [epFilter, setEpFilter] = useState<"all" | "watched" | "unwatched">("all");
  const [editOpen, setEditOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);

  // Full editable fields for Series
  const [editTitle, setEditTitle] = useState("");
  const [editFirstAirDate, setEditFirstAirDate] = useState("");
  const [editLastAirDate, setEditLastAirDate] = useState("");
  const [editRuntime, setEditRuntime] = useState("");
  const [editSeriesStatus, setEditSeriesStatus] = useState("");
  const [editStatus, setEditStatus] = useState("watching");
  const [editRating, setEditRating] = useState("");
  const [editNotes, setEditNotes] = useState("");

  const syncEditFields = (res: any) => {
    setEditTitle(res.title || "");
    setEditFirstAirDate(res.release_date || (res.release_year ? String(res.release_year) : ""));
    setEditLastAirDate(res.finale_date || "");
    setEditRuntime(res.official_runtime_minutes != null ? String(res.official_runtime_minutes) : "");
    setEditSeriesStatus(res.series_status || "");
    setEditStatus(res.status || "plan_to_watch");
    setEditRating(res.user_rating != null ? String(res.user_rating) : "");
    setEditNotes(res.custom_notes || res.review_text || "");
  };

  const load = async () => {
    if (!id) {
      setNotFoundError("No series ID was provided.");
      return;
    }
    try {
      setNotFoundError(null);
      const res = await api.getTitle(String(id));
      setSeries(res);
      syncEditFields(res);
      if (res.seasons?.length > 0 && !res.seasons.some((s: any) => s.season_number === selectedSeason)) {
        setSelectedSeason(res.seasons[0].season_number);
      }
    } catch (err: any) {
      setSeries(null);
      setNotFoundError(err?.message || "TV series not found.");
    }
  };

  useEffect(() => {
    load();
  }, [id]);

  if (notFoundError) {
    return (
      <div className="bg-[#262a2e] border border-[#32373d] rounded p-6 max-w-lg space-y-3">
        <h1 className="text-base font-semibold text-white">TV Series Not Found</h1>
        <p className="text-xs text-[#9ca3af]">{notFoundError}</p>
        <Link href="/tv" className="inline-block text-xs text-[#a78bfa] hover:underline">
          ← Back to TV Shows
        </Link>
      </div>
    );
  }

  if (!series) return <div className="text-xs text-[#9ca3af]">Loading TV series details...</div>;

  const rt = series.runtime_analysis || {};
  const seasons = series.seasons || [];
  const activeSeason = seasons.find((s: any) => s.season_number === selectedSeason);
  const episodes: Episode[] = (activeSeason?.episodes || []).filter((ep: Episode) => {
    if (epFilter === "watched") return ep.watched;
    if (epFilter === "unwatched") return !ep.watched;
    return true;
  });

  const saveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const yearMatch = editFirstAirDate.match(/\b(19\d{2}|20\d{2})\b/);
      await api.updateTitle(series.id, {
        title: editTitle.trim() || series.title,
        release_date: editFirstAirDate.trim() || null,
        release_year: yearMatch ? Number(yearMatch[1]) : series.release_year,
        finale_date: editLastAirDate.trim() || null,
        official_runtime_minutes: editRuntime ? Number(editRuntime) : null,
        series_status: editSeriesStatus.trim() || null,
        status: editStatus,
        custom_notes: editNotes,
        mark_manual_override: true
      });
      await api.setRating(series.id, {
        rating: editRating ? Number(editRating) : null,
        review_text: editNotes || null,
        private_notes: editNotes || null
      });
      setEditOpen(false);
      await load();
    } finally {
      setSaving(false);
    }
  };

  const confirmDelete = async () => {
    setDeleting(true);
    try {
      await api.deleteTitle(series.id);
      setDeleteOpen(false);
      router.push("/tv");
      router.refresh();
    } finally {
      setDeleting(false);
    }
  };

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
        onOpenActivity={() => document.getElementById("episodes-section")?.scrollIntoView({ behavior: "smooth" })}
        onOpenEdit={() => {
          syncEditFields(series);
          setEditOpen(true);
        }}
        onDelete={() => setDeleteOpen(true)}
      />

      <section id="episodes-section" className="space-y-2.5">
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

      <Modal open={editOpen} title="Edit Series Details" onClose={() => setEditOpen(false)}>
        <form onSubmit={saveEdit} className="space-y-3 text-xs max-h-[75vh] overflow-y-auto pr-1">
          <div>
            <label className="block text-[#9ca3af] mb-1">Title</label>
            <input
              type="text"
              value={editTitle}
              onChange={(e) => setEditTitle(e.target.value)}
              className="w-full bg-[#171a1d] border border-[#32373d] rounded px-2.5 py-1.5 text-white"
              required
            />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block text-[#9ca3af] mb-1">First Air Date</label>
              <input
                type="text"
                placeholder="YYYY-MM-DD"
                value={editFirstAirDate}
                onChange={(e) => setEditFirstAirDate(e.target.value)}
                className="w-full bg-[#171a1d] border border-[#32373d] rounded px-2.5 py-1.5 text-white"
              />
            </div>
            <div>
              <label className="block text-[#9ca3af] mb-1">Last Air Date</label>
              <input
                type="text"
                placeholder="YYYY-MM-DD"
                value={editLastAirDate}
                onChange={(e) => setEditLastAirDate(e.target.value)}
                className="w-full bg-[#171a1d] border border-[#32373d] rounded px-2.5 py-1.5 text-white"
              />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2 bg-[#171a1d] border border-[#32373d] rounded p-2 text-[#9ca3af]">
            <div>Seasons: <span className="text-white">{seasons.filter((s: any) => s.season_number > 0).length}</span></div>
            <div>Watched Progress: <span className="text-white">{rt.episodes_watched ?? 0} / {rt.total_episodes ?? 0} eps</span></div>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block text-[#9ca3af] mb-1">Episode Runtime (min)</label>
              <input
                type="number"
                min={1}
                value={editRuntime}
                onChange={(e) => setEditRuntime(e.target.value)}
                className="w-full bg-[#171a1d] border border-[#32373d] rounded px-2.5 py-1.5 text-white"
              />
            </div>
            <div>
              <label className="block text-[#9ca3af] mb-1">Series Status</label>
              <input
                type="text"
                placeholder="Returning Series / Ended"
                value={editSeriesStatus}
                onChange={(e) => setEditSeriesStatus(e.target.value)}
                className="w-full bg-[#171a1d] border border-[#32373d] rounded px-2.5 py-1.5 text-white"
              />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block text-[#9ca3af] mb-1">Library / Watch Status</label>
              <select
                value={editStatus}
                onChange={(e) => setEditStatus(e.target.value)}
                className="w-full bg-[#171a1d] border border-[#32373d] rounded px-2.5 py-1.5 text-white"
              >
                <option value="watched">Watched</option>
                <option value="watching">Watching</option>
                <option value="watchlist">Watchlist</option>
                <option value="pending">Pending</option>
                <option value="plan_to_watch">Plan to Watch</option>
                <option value="on_hold">On Hold</option>
                <option value="dropped">Dropped</option>
              </select>
            </div>
            <div>
              <label className="block text-[#9ca3af] mb-1">Rating (0 - 10)</label>
              <input
                type="number"
                step="0.5"
                min={0}
                max={10}
                value={editRating}
                onChange={(e) => setEditRating(e.target.value)}
                className="w-full bg-[#171a1d] border border-[#32373d] rounded px-2.5 py-1.5 text-white"
              />
            </div>
          </div>
          <div>
            <label className="block text-[#9ca3af] mb-1">Notes</label>
            <textarea
              rows={3}
              value={editNotes}
              onChange={(e) => setEditNotes(e.target.value)}
              className="w-full bg-[#171a1d] border border-[#32373d] rounded px-2.5 py-1.5 text-white"
            />
          </div>
          <div className="flex justify-end gap-2">
            <ActionButton type="button" variant="neutral" onClick={() => setEditOpen(false)}>Cancel</ActionButton>
            <ActionButton type="submit" variant="green" disabled={saving}>{saving ? "Saving..." : "Save Changes"}</ActionButton>
          </div>
        </form>
      </Modal>

      <Modal open={deleteOpen} title="Delete Series from Library" onClose={() => setDeleteOpen(false)}>
        <div className="space-y-3 text-xs">
          <p className="text-[#d1d5db]">
            Are you sure you want to remove <span className="font-semibold text-white">{series.title}</span> from your library?
            This will remove your library entry, episode progress, and viewing sessions for this series, while keeping unrelated watch history intact.
          </p>
          <div className="flex justify-end gap-2">
            <ActionButton variant="neutral" onClick={() => setDeleteOpen(false)}>Cancel</ActionButton>
            <ActionButton variant="danger" onClick={confirmDelete} disabled={deleting}>
              {deleting ? "Deleting..." : "Delete"}
            </ActionButton>
          </div>
        </div>
      </Modal>
    </div>
  );
}
