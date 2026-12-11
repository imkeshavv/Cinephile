"use client";
import React, { useEffect, useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import { StatusBadge } from "@/components/StatusBadge";

export default function FranchisesPage() {
  const [orderBy, setOrderBy] = useState("release");
  const [franchises, setFranchises] = useState<any[]>([]);

  useEffect(() => {
    api.getFranchises(orderBy).then((r) => setFranchises(r.franchises || []));
  }, [orderBy]);

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <h1 className="text-base font-semibold text-white">Franchise & Cinematic Universe Tracker</h1>
        <div className="flex gap-1.5">
          {(["release", "chronological", "franchise"] as const).map((ord) => (
            <button
              key={ord}
              onClick={() => setOrderBy(ord)}
              className={`px-2.5 py-1 rounded text-xs capitalize border ${
                orderBy === ord
                  ? "bg-[#7c3aed] border-[#7c3aed] text-white"
                  : "bg-[#262a2e] border-[#32373d] text-[#d1d5db]"
              }`}
            >
              {ord} Order
            </button>
          ))}
        </div>
      </div>

      {franchises.length === 0 ? (
        <p className="text-xs text-[#9ca3af] bg-[#262a2e] border border-[#32373d] rounded p-4">
          No franchise relationships recorded yet. Link sequels, prequels, or shared universes via movie pages or API.
        </p>
      ) : (
        <div className="space-y-4">
          {franchises.map((f) => (
            <div key={f.franchise_name} className="bg-[#262a2e] border border-[#32373d] rounded p-4 space-y-3">
              <div className="flex items-center justify-between flex-wrap gap-2">
                <div>
                  <h2 className="text-sm font-semibold text-white">{f.franchise_name}</h2>
                  <p className="text-[11px] text-[#9ca3af]">
                    {f.watched_titles}/{f.total_titles} watched ({f.completion_percentage}%) • Official Runtime: {f.known_official_runtime_minutes}m
                  </p>
                </div>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-2">
                {f.items.map((item: any, idx: number) => (
                  <Link
                    key={item.title_id}
                    href={`/${item.media_type === "movie" ? "movies" : "tv"}/${item.title_id}`}
                    className="bg-[#171a1d] border border-[#32373d] rounded p-2.5 flex items-center justify-between hover:border-[#7c3aed]"
                  >
                    <div className="min-w-0">
                      <div className="text-xs font-medium text-white truncate">
                        {idx + 1}. {item.title}
                      </div>
                      <div className="text-[11px] text-[#9ca3af]">
                        {item.release_year || "—"} • {item.official_runtime_minutes ? `${item.official_runtime_minutes}m` : "Unknown"}
                      </div>
                    </div>
                    <StatusBadge status={item.watch_status} />
                  </Link>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
