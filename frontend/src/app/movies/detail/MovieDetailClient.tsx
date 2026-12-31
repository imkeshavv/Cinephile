"use client";
import React, { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { api } from "@/lib/api";
import { ActionButton } from "@/components/ActionButton";
import { Modal } from "@/components/Modal";
import { MovieDetailHeader } from "@/components/MovieDetailHeader";
import { ViewingHistoryItem } from "@/components/ViewingHistoryItem";

export default function MovieDetailPage({ idProp }: { idProp?: string }) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const id = idProp || searchParams.get("id");
  const [movie, setMovie] = useState<any>(null);
  const [notFoundError, setNotFoundError] = useState<string | null>(null);
  const [rewatchPrompt, setRewatchPrompt] = useState<string | null>(null);
  const [partialOpen, setPartialOpen] = useState(false);
  const [partialMins, setPartialMins] = useState("45");
  const [editOpen, setEditOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [saving, setSaving] = useState(false);

  // Full editable fields for Movie
  const [editTitle, setEditTitle] = useState("");
  const [editReleaseDate, setEditReleaseDate] = useState("");
  const [editRuntime, setEditRuntime] = useState("");
  const [editGenres, setEditGenres] = useState("");
  const [editOverview, setEditOverview] = useState("");
  const [editStatus, setEditStatus] = useState("plan_to_watch");
  const [editRating, setEditRating] = useState("");
  const [editNotes, setEditNotes] = useState("");

  const syncEditFields = (res: any) => {
    setEditTitle(res.title || "");
    setEditReleaseDate(res.release_date || (res.release_year ? String(res.release_year) : ""));
    setEditRuntime(res.official_runtime_minutes != null ? String(res.official_runtime_minutes) : "");
    setEditGenres((res.genres || []).map((g: any) => g.name || g).join(", "));
    setEditOverview(res.overview || "");
    setEditStatus(res.status || "plan_to_watch");
    setEditRating(res.user_rating != null ? String(res.user_rating) : "");
    setEditNotes(res.custom_notes || res.review_text || "");
  };

  const load = async () => {
    if (!id) {
      setNotFoundError("No movie ID was provided.");
      return;
    }
    try {
      setNotFoundError(null);
      const res = await api.getTitle(String(id));
      setMovie(res);
      syncEditFields(res);
      if ((!res.poster_url || !res.official_runtime_minutes) && res.id) {
        api.refreshTitleMetadata(res.id).then((ref) => {
          if (ref?.refreshed && ref?.title) {
            setMovie(ref.title);
            syncEditFields(ref.title);
          }
        }).catch(() => {});
      }
    } catch (err: any) {
      setMovie(null);
      setNotFoundError(err?.message || "Movie not found.");
    }
  };

  useEffect(() => {
    load();
  }, [id]);

  if (notFoundError) {
    return (
      <div className="bg-[#262a2e] border border-[#32373d] rounded p-6 max-w-lg space-y-3">
        <h1 className="text-base font-semibold text-white">Movie Not Found</h1>
        <p className="text-xs text-[#9ca3af]">{notFoundError}</p>
        <Link href="/movies" className="inline-block text-xs text-[#a78bfa] hover:underline">
          ← Back to Movies
        </Link>
      </div>
    );
  }

  if (!movie) return <div className="text-xs text-[#9ca3af]">Loading movie details...</div>;

  const markWatched = async (confirmRewatch = false) => {
    try {
      const res = await api.recordSession({
        title_id: movie.id,
        complete_event: true,
        confirm_rewatch: confirmRewatch
      });
      if (res.status === "needs_rewatch_confirmation") {
        setRewatchPrompt(res.message);
        return;
      }
      setRewatchPrompt(null);
      await load();
    } catch (err: any) {
      setNotFoundError(err?.message || "Failed to mark movie as watched.");
    }
  };

  const logPartial = async (e: React.FormEvent) => {
    e.preventDefault();
    await api.recordSession({
      title_id: movie.id,
      actual_minutes_watched: Number(partialMins),
      is_partial: true
    });
    setPartialOpen(false);
    await load();
  };

  const saveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const yearMatch = editReleaseDate.match(/\b(19\d{2}|20\d{2})\b/);
      const genresList = editGenres
        .split(",")
        .map((g) => g.trim())
        .filter(Boolean);
      await api.updateTitle(movie.id, {
        title: editTitle.trim() || movie.title,
        release_date: editReleaseDate.trim() || null,
        release_year: yearMatch ? Number(yearMatch[1]) : movie.release_year,
        official_runtime_minutes: editRuntime ? Number(editRuntime) : null,
        genres: genresList,
        overview: editOverview,
        status: editStatus,
        custom_notes: editNotes,
        mark_manual_override: true
      });
      await api.setRating(movie.id, {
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
      await api.deleteTitle(movie.id);
      setDeleteOpen(false);
      router.push("/movies");
      router.refresh();
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="space-y-5">
      <MovieDetailHeader
        movie={movie}
        onMarkWatched={() => markWatched(false)}
        onToggleFavorite={async () => {
          await api.updateTitle(movie.id, { is_favorite: !movie.is_favorite });
          await load();
        }}
        onOpenLists={() => {}}
        onOpenActivity={() => document.getElementById("history-section")?.scrollIntoView({ behavior: "smooth" })}
        onOpenEdit={() => {
          syncEditFields(movie);
          setEditOpen(true);
        }}
        onDelete={() => setDeleteOpen(true)}
        onRefreshMetadata={async () => {
          const ref = await api.refreshTitleMetadata(movie.id);
          if (ref?.title) {
            setMovie(ref.title);
            syncEditFields(ref.title);
          }
        }}
        onTrackPartial={() => setPartialOpen(true)}
      />

      {(movie.relationships?.outgoing?.length > 0 || movie.relationships?.incoming?.length > 0) && (
        <section className="bg-[#262a2e] border border-[#32373d] rounded p-3 space-y-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-[#9ca3af]">
            Franchise & Related Movies
          </h2>
          <div className="flex flex-wrap gap-2">
            {[...(movie.relationships.outgoing || []), ...(movie.relationships.incoming || [])].map((r: any) => (
              <Link
                key={`${r.id}-${r.related_title}`}
                href={`/${r.related_media_type === "movie" ? "movies" : "tv"}/${r.target_title_id === movie.id ? r.source_title_id : r.target_title_id}`}
                className="px-2.5 py-1.5 rounded bg-[#171a1d] border border-[#32373d] text-xs hover:border-[#7c3aed]"
              >
                <span className="text-[#a78bfa] capitalize mr-1.5">{r.relationship_type.replace("_", " ")}:</span>
                <span className="text-white">{r.related_title}</span>
              </Link>
            ))}
          </div>
        </section>
      )}

      <section id="history-section" className="space-y-2">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-[#9ca3af]">My Viewing History</h2>
        <div className="space-y-2">
          {(movie.watch_sessions || []).map((s: any) => (
            <ViewingHistoryItem key={s.id} session={{ ...s, title: movie.title, media_type: movie.media_type }} />
          ))}
          {(!movie.watch_sessions || movie.watch_sessions.length === 0) && (
            <p className="text-xs text-[#9ca3af] bg-[#262a2e] border border-[#32373d] rounded p-3">
              No viewing sessions recorded for this movie yet.
            </p>
          )}
        </div>
      </section>

      <Modal open={!!rewatchPrompt} title="Confirm Rewatch" onClose={() => setRewatchPrompt(null)}>
        <div className="space-y-3 text-xs">
          <p className="text-[#d1d5db]">{rewatchPrompt}</p>
          <div className="flex justify-end gap-2">
            <ActionButton variant="neutral" onClick={() => setRewatchPrompt(null)}>Cancel</ActionButton>
            <ActionButton variant="orange" onClick={() => markWatched(true)}>Record Rewatch</ActionButton>
          </div>
        </div>
      </Modal>

      <Modal open={partialOpen} title="Log Partial Viewing Session" onClose={() => setPartialOpen(false)}>
        <form onSubmit={logPartial} className="space-y-3 text-xs">
          <div>
            <label className="block text-[#9ca3af] mb-1">Actual Minutes Watched</label>
            <input
              type="number"
              min={1}
              value={partialMins}
              onChange={(e) => setPartialMins(e.target.value)}
              className="w-full bg-[#171a1d] border border-[#32373d] rounded px-2.5 py-1.5 text-white"
              required
            />
          </div>
          <div className="flex justify-end gap-2">
            <ActionButton type="button" variant="neutral" onClick={() => setPartialOpen(false)}>Cancel</ActionButton>
            <ActionButton type="submit" variant="purple">Save Partial Session</ActionButton>
          </div>
        </form>
      </Modal>

      <Modal open={editOpen} title="Edit Movie Details" onClose={() => setEditOpen(false)}>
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
              <label className="block text-[#9ca3af] mb-1">Release Date</label>
              <input
                type="text"
                placeholder="YYYY-MM-DD"
                value={editReleaseDate}
                onChange={(e) => setEditReleaseDate(e.target.value)}
                className="w-full bg-[#171a1d] border border-[#32373d] rounded px-2.5 py-1.5 text-white"
              />
            </div>
            <div>
              <label className="block text-[#9ca3af] mb-1">Runtime (minutes)</label>
              <input
                type="number"
                min={1}
                value={editRuntime}
                onChange={(e) => setEditRuntime(e.target.value)}
                className="w-full bg-[#171a1d] border border-[#32373d] rounded px-2.5 py-1.5 text-white"
              />
            </div>
          </div>
          <div>
            <label className="block text-[#9ca3af] mb-1">Genres (comma-separated)</label>
            <input
              type="text"
              value={editGenres}
              onChange={(e) => setEditGenres(e.target.value)}
              className="w-full bg-[#171a1d] border border-[#32373d] rounded px-2.5 py-1.5 text-white"
            />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block text-[#9ca3af] mb-1">Watched Status</label>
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
            <label className="block text-[#9ca3af] mb-1">Description</label>
            <textarea
              rows={3}
              value={editOverview}
              onChange={(e) => setEditOverview(e.target.value)}
              className="w-full bg-[#171a1d] border border-[#32373d] rounded px-2.5 py-1.5 text-white"
            />
          </div>
          <div>
            <label className="block text-[#9ca3af] mb-1">Notes</label>
            <textarea
              rows={2}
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

      <Modal open={deleteOpen} title="Delete Movie from Library" onClose={() => setDeleteOpen(false)}>
        <div className="space-y-3 text-xs">
          <p className="text-[#d1d5db]">
            Are you sure you want to remove <span className="font-semibold text-white">{movie.title}</span> from your library?
            This will remove your library entry, watch progress, and viewing sessions for this title, while keeping unrelated watch history intact.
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
