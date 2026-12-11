"use client";
import React, { useEffect, useState } from "react";
import { Clock } from "lucide-react";
import { api } from "@/lib/api";
import { PosterCard } from "@/components/PosterCard";

export default function PendingPage() {
  const [items, setItems] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api
      .listTitles({ pending_only: true, page_size: 100 })
      .then((res) => setItems(res.items || []))
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2">
        <Clock className="w-4 h-4 text-cyan-400" />
        <h1 className="text-base font-bold text-white">Pending Queue</h1>
      </div>
      <p className="text-xs text-slate-400">
        Movies, web series, and upcoming seasons queued as pending by you or ORBIT.
      </p>

      {loading ? (
        <div className="text-xs text-cyan-300">Loading pending queue...</div>
      ) : items.length > 0 ? (
        <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-6 gap-3">
          {items.map((item) => (
            <PosterCard key={item.id} item={item} />
          ))}
        </div>
      ) : (
        <div className="orbit-glass rounded-xl p-4 text-xs text-slate-400">
          No pending titles right now. Ask ORBIT to move a title or season to pending anytime.
        </div>
      )}
    </div>
  );
}
