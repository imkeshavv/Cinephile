"use client";
import React, { useEffect, useState } from "react";
import { Check, EyeOff, ThumbsDown, ThumbsUp } from "lucide-react";
import { api } from "@/lib/api";
import { RecommendationCard } from "@/components/RecommendationCard";

const CATEGORIES = [
  "",
  "Taste Match",
  "Director Match",
  "Story Match",
  "Hidden Gems",
  "Discovery Mode",
  "Related to My Favorites",
  "Continue Watching"
];

export default function RecommendationsPage() {
  const [category, setCategory] = useState("");
  const [data, setData] = useState<any>(null);
  const [notice, setNotice] = useState("");

  const load = () => api.getRecommendations(category || undefined).then(setData);

  useEffect(() => {
    void load();
  }, [category]);

  const sendFeedback = async (rec: any, feedback_type: "like" | "dislike" | "not_interested" | "already_watched") => {
    await api.submitRecFeedback({
      title_id: rec.title_id,
      title_name: rec.title,
      feedback_type
    });
    setNotice(`Recorded "${feedback_type.replace("_", " ")}" for ${rec.title}. Updating recommendations...`);
    await load();
  };

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-base font-bold text-white">ORBIT Recommendation Engine</h1>
        <p className="text-xs text-slate-400">
          Hybrid content & Cinema DNA scoring with live feedback learning.
        </p>
      </div>

      {notice && (
        <div className="orbit-glass rounded-lg px-3 py-2 text-xs text-cyan-200">{notice}</div>
      )}

      <div className="flex flex-wrap gap-1.5">
        {CATEGORIES.map((c) => (
          <button
            key={c || "all"}
            onClick={() => setCategory(c)}
            className={`px-2.5 py-1 rounded-lg text-xs border transition-colors ${
              category === c
                ? "bg-cyan-500/20 border-cyan-400 text-cyan-200"
                : "orbit-glass text-slate-300 hover:border-cyan-400/40"
            }`}
          >
            {c || "All Categories"}
          </button>
        ))}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        {(data?.recommendations || []).map((rec: any) => (
          <div key={rec.title_id} className="space-y-1.5">
            <RecommendationCard rec={rec} />
            <div className="flex flex-wrap gap-1.5 px-1">
              <button
                type="button"
                onClick={() => sendFeedback(rec, "like")}
                className="text-[11px] px-2 py-1 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 hover:bg-emerald-500/25 inline-flex items-center gap-1"
              >
                <ThumbsUp className="w-3 h-3" /> Like
              </button>
              <button
                type="button"
                onClick={() => sendFeedback(rec, "dislike")}
                className="text-[11px] px-2 py-1 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30 hover:bg-amber-500/25 inline-flex items-center gap-1"
              >
                <ThumbsDown className="w-3 h-3" /> Dislike
              </button>
              <button
                type="button"
                onClick={() => sendFeedback(rec, "not_interested")}
                className="text-[11px] px-2 py-1 rounded bg-slate-800 text-slate-300 border border-slate-700 hover:bg-slate-700 inline-flex items-center gap-1"
              >
                <EyeOff className="w-3 h-3" /> Not Interested
              </button>
              <button
                type="button"
                onClick={() => sendFeedback(rec, "already_watched")}
                className="text-[11px] px-2 py-1 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 hover:bg-cyan-500/25 inline-flex items-center gap-1"
              >
                <Check className="w-3 h-3" /> Already Watched
              </button>
            </div>
          </div>
        ))}
      </div>
      {data && (!data.recommendations || data.recommendations.length === 0) && (
        <p className="text-xs text-slate-400 orbit-glass rounded-xl p-4">
          No unwatched recommendations in this category yet. Add more titles or adjust filters.
        </p>
      )}
    </div>
  );
}
