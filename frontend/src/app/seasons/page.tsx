"use client";
import React, { useEffect, useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import { StatusBadge } from "@/components/StatusBadge";

export default function SeasonsPage() {
  const [shows, setShows] = useState<any[]>([]);
  useEffect(() => {
    api.listTitles({ media_type: "series", page_size: 100 }).then((r) => setShows(r.items || []));
  }, []);
  return (
    <div className="space-y-4">
      <h1 className="text-base font-semibold text-white">TV Seasons Tracker</h1>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        {shows.map((s) => (
          <Link
            key={s.id}
            href={`/tv/${s.id}`}
            className="bg-[#262a2e] border border-[#32373d] rounded p-3 flex items-center justify-between hover:border-[#7c3aed]"
          >
            <div>
              <div className="text-xs font-semibold text-white">{s.title}</div>
              <div className="text-[11px] text-[#9ca3af]">{s.release_year || "—"}</div>
            </div>
            <StatusBadge status={s.status} />
          </Link>
        ))}
        {shows.length === 0 && (
          <p className="text-xs text-[#9ca3af] bg-[#262a2e] border border-[#32373d] rounded p-3">
            No TV series in your library yet.
          </p>
        )}
      </div>
    </div>
  );
}
