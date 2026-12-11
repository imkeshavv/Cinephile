"use client";
import React, { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { api } from "@/lib/api";
import { ActionButton } from "@/components/ActionButton";
import { Modal } from "@/components/Modal";
import { MovieDetailHeader } from "@/components/MovieDetailHeader";
import { ViewingHistoryItem } from "@/components/ViewingHistoryItem";

export default function MovieDetailPage() {
  const searchParams = useSearchParams();
  const id = searchParams.get("id");
  const [movie, setMovie] = useState<any>(null);
  const [rewatchPrompt, setRewatchPrompt] = useState<string | null>(null);
  const [partialOpen, setPartialOpen] = useState(false);
  const [partialMins, setPartialMins] = useState("45");
  const [editOpen, setEditOpen] = useState(false);
  const [editRating, setEditRating] = useState("");
  const [editReview, setEditReview] = useState("");

  const load = async () => {
    const res = await api.getTitle(String(id));
    setMovie(res);
    setEditRating(res.user_rating != null ? String(res.user_rating) : "");
    setEditReview(res.review_text || "");
  };

  useEffect(() => {
    if (id) load();
  }, [id]);

  if (!movie) return <div className="text-xs text-[#9ca3af]">Loading movie details...</div>;

  const markWatched = async (confirmRewatch = false) => {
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
    await api.setRating(movie.id, {
      rating: editRating ? Number(editRating) : null,
      review_text: editReview || null
    });
    setEditOpen(false);
    await load();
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
        onOpenEdit={() => setEditOpen(true)}
        onTrackPartial={() => setPartialOpen(true)}
      />

      {/* Franchise & Related Connections */}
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

      {/* Viewing History */}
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

      <Modal open={editOpen} title="Rate & Review" onClose={() => setEditOpen(false)}>
        <form onSubmit={saveEdit} className="space-y-3 text-xs">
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
          <div>
            <label className="block text-[#9ca3af] mb-1">Review</label>
            <textarea
              rows={3}
              value={editReview}
              onChange={(e) => setEditReview(e.target.value)}
              className="w-full bg-[#171a1d] border border-[#32373d] rounded px-2.5 py-1.5 text-white"
            />
          </div>
          <div className="flex justify-end gap-2">
            <ActionButton type="button" variant="neutral" onClick={() => setEditOpen(false)}>Cancel</ActionButton>
            <ActionButton type="submit" variant="green">Save</ActionButton>
          </div>
        </form>
      </Modal>
    </div>
  );
}
