"use client";
import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { Bell, Menu, Search, User } from "lucide-react";

export function Topbar({
  onToggleMobileNav,
  hasOrbitAccess = false,
  displayName = "Cinephile",
}: {
  onToggleMobileNav: () => void;
  hasOrbitAccess?: boolean;
  displayName?: string;
}) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("all");

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    const target = category === "series" ? "/tv" : category === "anime" ? "/anime" : "/movies";
    router.push(`${target}?search=${encodeURIComponent(query.trim())}`);
  };

  return (
    <header className="h-12 bg-[#171a1d] border-b border-[#2b3036] px-4 flex items-center justify-between gap-3 sticky top-0 z-30">
      <div className="flex items-center gap-2 flex-1 max-w-xl">
        <button
          onClick={onToggleMobileNav}
          className="md:hidden p-1.5 rounded text-[#9ca3af] hover:text-white hover:bg-[#262a2e]"
        >
          <Menu className="w-4 h-4" />
        </button>

        <form onSubmit={handleSearch} className="flex items-center flex-1 gap-1.5">
          <div className="relative flex-1">
            <Search className="w-3.5 h-3.5 text-[#6b7280] absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search for movies, shows..."
              className="w-full bg-[#202326] border border-[#32373d] rounded pl-8 pr-3 py-1 text-xs text-white placeholder-[#6b7280] focus:outline-none focus:border-[#7c3aed]"
            />
          </div>
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="bg-[#202326] border border-[#32373d] rounded px-2 py-1 text-xs text-[#d1d5db] focus:outline-none"
          >
            <option value="all">All Media</option>
            <option value="movie">Movies</option>
            <option value="series">TV Shows</option>
            <option value="anime">Anime</option>
          </select>
        </form>
      </div>

      <div className="flex items-center gap-2">
        {hasOrbitAccess && (
          <button
            onClick={() => router.push("/agent")}
            title="Recent Agent Activity"
            className="p-1.5 rounded text-[#9ca3af] hover:text-white hover:bg-[#262a2e]"
          >
            <Bell className="w-4 h-4" />
          </button>
        )}
        <button
          onClick={() => router.push("/subscription")}
          title="Profile & Subscription"
          className="flex items-center gap-1.5 px-2 py-1 rounded bg-[#262a2e] border border-[#32373d] text-xs text-[#e5e7eb] hover:border-[#4b5563]"
        >
          <User className="w-3.5 h-3.5 text-[#a78bfa]" />
          <span className="hidden sm:inline">{displayName}</span>
        </button>
      </div>
    </header>
  );
}
