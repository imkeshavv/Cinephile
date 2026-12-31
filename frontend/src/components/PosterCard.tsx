"use client";
import React from "react";
import Link from "next/link";
import { Film, Star, Tv } from "lucide-react";
import { LibraryTitle } from "@/lib/types";
import { StatusBadge } from "./StatusBadge";

export function PosterCard({ item }: { item: LibraryTitle }) {
  const href = item.media_type === "movie" ? `/movies/detail?id=${item.id}` : `/tv/detail?id=${item.id}`;
  return (
    <Link
      href={href}
      className="group block bg-[#262a2e] border border-[#32373d] rounded overflow-hidden hover:border-[#4b5563] transition-colors"
    >
      <div className="relative aspect-[2/3] bg-[#1a1d20] overflow-hidden">
        {item.poster_url ? (
          <img
            src={item.poster_url}
            alt={item.title}
            loading="lazy"
            decoding="async"
            className="w-full h-full object-cover group-hover:scale-[1.02] transition-transform duration-200"
          />
        ) : (
          <div className="w-full h-full flex flex-col items-center justify-center text-[#6b7280] p-2 text-center">
            {item.media_type === "movie" ? <Film className="w-7 h-7 mb-1.5" /> : <Tv className="w-7 h-7 mb-1.5" />}
            <span className="text-[11px] line-clamp-2">{item.title}</span>
          </div>
        )}
        {item.user_rating != null && (
          <span className="absolute top-1.5 right-1.5 flex items-center gap-0.5 bg-[#171a1d]/90 text-[#facc15] text-[11px] font-semibold px-1.5 py-0.5 rounded">
            <Star className="w-3 h-3 fill-current" />
            {item.user_rating}
          </span>
        )}
      </div>
      <div className="p-2 space-y-1">
        <div className="text-xs font-medium text-[#e5e7eb] truncate" title={item.title}>
          {item.title}
        </div>
        <div className="flex items-center justify-between gap-1 text-[11px] text-[#9ca3af]">
          <span>{item.release_year || "—"}</span>
          <StatusBadge status={item.status} />
        </div>
      </div>
    </Link>
  );
}
