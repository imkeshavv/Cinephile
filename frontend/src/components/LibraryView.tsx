"use client";
import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Grid, List as ListIcon, Plus, Search } from "lucide-react";
import { api } from "@/lib/api";
import { LibraryTitle } from "@/lib/types";
import { ActionButton } from "./ActionButton";
import { DataTable } from "./DataTable";
import { Modal } from "./Modal";
import { PosterCard } from "./PosterCard";
import { StatusBadge } from "./StatusBadge";

interface LibraryViewProps {
  heading: string;
  mediaType?: "movie" | "series" | "anime";
  watchlistOnly?: boolean;
}

export function LibraryView({ heading, mediaType, watchlistOnly }: LibraryViewProps) {
  const [items, setItems] = useState<LibraryTitle[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [viewMode, setViewMode] = useState<"grid" | "list">("grid");
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [genre, setGenre] = useState("");
  const [status, setStatus] = useState("");
  const [sortBy, setSortBy] = useState("updated_at");
  const [filtersReady, setFiltersReady] = useState(false);
  const reqIdRef = useRef(0);
  const [importOpen, setImportOpen] = useState(false);
  const [importQuery, setImportQuery] = useState("");
  const [manualYear, setManualYear] = useState("");
  const [manualRuntime, setManualRuntime] = useState("");
  const [importFeedback, setImportFeedback] = useState("");

  const load = async () => {
    const myId = ++reqIdRef.current;
    setLoading(true);
    try {
      const res = await api.listTitles({
        media_type: mediaType,
        watchlist_only: watchlistOnly || undefined,
        status: status || undefined,
        search: debouncedSearch || undefined,
        genre: genre || undefined,
        sort_by: sortBy
      });
      if (myId !== reqIdRef.current) return;
      setItems(res.items || []);
      setTotal(res.total || 0);
    } finally {
      if (myId === reqIdRef.current) {
        setLoading(false);
      }
    }
  };

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const initialSearch = params.get("search") || "";
    const initialGenre = params.get("genre") || "";
    setSearch(initialSearch);
    setDebouncedSearch(initialSearch);
    setGenre(initialGenre);
    setFiltersReady(true);
    const onSearch = (event: Event) => {
      const q = (event as CustomEvent<{ query: string }>).detail.query;
      setSearch(q);
      setDebouncedSearch(q);
    };
    const onFilter = (event: Event) => setGenre((event as CustomEvent<{ genre: string }>).detail.genre);
    window.addEventListener("cinephile:search", onSearch);
    window.addEventListener("cinephile:filter", onFilter);
    return () => { window.removeEventListener("cinephile:search", onSearch); window.removeEventListener("cinephile:filter", onFilter); };
  }, []);

  useEffect(() => {
    if (!filtersReady) return;
    const t = window.setTimeout(() => setDebouncedSearch(search), 300);
    return () => window.clearTimeout(t);
  }, [search, filtersReady]);

  useEffect(() => {
    if (!filtersReady) return;
    load();
  }, [filtersReady, mediaType, watchlistOnly, status, sortBy, debouncedSearch, genre]);

  const handleImport = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!importQuery.trim()) return;
    setImportFeedback("Importing...");
    try {
      const res = await api.oneCommandImport({
        query: importQuery.trim(),
        media_type: mediaType || "movie",
        in_watchlist: !!watchlistOnly
      });
      if (res.status === "provider_unconfigured") {
        // Offer clean local creation without fabricating external metadata
        await api.createTitle({
          media_type: mediaType || "movie",
          title: importQuery.trim(),
          release_year: manualYear ? Number(manualYear) : undefined,
          official_runtime_minutes: manualRuntime ? Number(manualRuntime) : undefined,
          status: watchlistOnly ? "watchlist" : "plan_to_watch",
          in_watchlist: !!watchlistOnly
        });
        setImportFeedback("Added locally (TMDB_API_KEY not configured for automatic external lookup).");
      } else {
        setImportFeedback(`Import status: ${res.status}`);
      }
      setImportQuery("");
      setManualYear("");
      setManualRuntime("");
      await load();
    } catch (err: any) {
      setImportFeedback(`Error: ${err.message}`);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div>
          <h1 className="text-base font-semibold text-white">{heading}</h1>
          <p className="text-xs text-[#9ca3af]">{total} title(s) in library</p>
        </div>
        <div className="flex items-center gap-2">
          <ActionButton variant="purple" onClick={() => setImportOpen(true)}>
            <Plus className="w-3.5 h-3.5" /> Add / Import Title
          </ActionButton>
          <div className="flex border border-[#32373d] rounded overflow-hidden">
            <button
              onClick={() => setViewMode("grid")}
              className={`p-1.5 ${viewMode === "grid" ? "bg-[#2d3238] text-white" : "bg-[#171a1d] text-[#9ca3af]"}`}
            >
              <Grid className="w-3.5 h-3.5" />
            </button>
            <button
              onClick={() => setViewMode("list")}
              className={`p-1.5 ${viewMode === "list" ? "bg-[#2d3238] text-white" : "bg-[#171a1d] text-[#9ca3af]"}`}
            >
              <ListIcon className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>

      {/* Compact Filter Bar */}
      <div className="flex flex-wrap items-center gap-2 bg-[#262a2e] border border-[#32373d] rounded p-2.5">
        <div className="relative flex-1 min-w-[180px]">
          <Search className="w-3.5 h-3.5 text-[#6b7280] absolute left-2.5 top-1/2 -translate-y-1/2" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && load()}
            placeholder="Filter by title..."
            className="w-full bg-[#171a1d] border border-[#32373d] rounded pl-8 pr-2.5 py-1 text-xs text-white"
          />
        </div>
        <select
          value={status}
          onChange={(e) => setStatus(e.target.value)}
          className="bg-[#171a1d] border border-[#32373d] rounded px-2 py-1 text-xs text-[#d1d5db]"
        >
          <option value="">All Statuses</option>
          <option value="watched">Watched</option>
          <option value="watching">Currently Watching</option>
          <option value="plan_to_watch">Plan to Watch</option>
          <option value="watchlist">Watchlist</option>
          <option value="on_hold">On Hold</option>
          <option value="dropped">Dropped</option>
        </select>
        <select
          value={sortBy}
          onChange={(e) => setSortBy(e.target.value)}
          className="bg-[#171a1d] border border-[#32373d] rounded px-2 py-1 text-xs text-[#d1d5db]"
        >
          <option value="updated_at">Recently Updated</option>
          <option value="added_at">Recently Added</option>
          <option value="title">Title</option>
          <option value="release_year">Release Year</option>
          <option value="rating">Rating</option>
        </select>
        <ActionButton variant="neutral" onClick={load}>
          Apply
        </ActionButton>
      </div>

      {loading ? (
        <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-6 gap-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <div key={i} className="aspect-[2/3] bg-[#262a2e] border border-[#32373d] rounded animate-pulse" />
          ))}
        </div>
      ) : items.length === 0 ? (
        <div className="bg-[#262a2e] border border-[#32373d] rounded p-8 text-center space-y-2">
          <p className="text-xs text-[#9ca3af]">No titles match your current filters.</p>
          <ActionButton variant="purple" onClick={() => setImportOpen(true)}>
            <Plus className="w-3.5 h-3.5" /> Add your first title
          </ActionButton>
        </div>
      ) : viewMode === "grid" ? (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 lg:grid-cols-6 gap-3">
          {items.map((item) => (
            <PosterCard key={item.id} item={item} />
          ))}
        </div>
      ) : (
        <DataTable
          rows={items}
          columns={[
            {
              key: "title",
              header: "Title",
              render: (r) => (
                <Link
                  href={r.media_type === "movie" ? `/movies/detail?id=${r.id}` : `/tv/detail?id=${r.id}`}
                  className="font-medium text-white hover:text-[#a78bfa]"
                >
                  {r.title}
                </Link>
              )
            },
            { key: "year", header: "Year", render: (r) => r.release_year || "—" },
            { key: "runtime", header: "Runtime", render: (r) => (r.official_runtime_minutes ? `${r.official_runtime_minutes}m` : "—") },
            { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
            { key: "rating", header: "Rating", render: (r) => (r.user_rating != null ? `${r.user_rating}/10` : "—") }
          ]}
        />
      )}

      <Modal open={importOpen} title="One-Command Cinema Import" onClose={() => setImportOpen(false)}>
        <form onSubmit={handleImport} className="space-y-3 text-xs">
          <div>
            <label className="block text-[#9ca3af] mb-1">Title</label>
            <input
              value={importQuery}
              onChange={(e) => setImportQuery(e.target.value)}
              placeholder="e.g., Interstellar, Arcane, Dune"
              className="w-full bg-[#171a1d] border border-[#32373d] rounded px-2.5 py-1.5 text-white"
              required
            />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block text-[#9ca3af] mb-1">Year (optional fallback)</label>
              <input
                value={manualYear}
                onChange={(e) => setManualYear(e.target.value)}
                placeholder="2014"
                className="w-full bg-[#171a1d] border border-[#32373d] rounded px-2.5 py-1.5 text-white"
              />
            </div>
            <div>
              <label className="block text-[#9ca3af] mb-1">Runtime mins (optional)</label>
              <input
                value={manualRuntime}
                onChange={(e) => setManualRuntime(e.target.value)}
                placeholder="169"
                className="w-full bg-[#171a1d] border border-[#32373d] rounded px-2.5 py-1.5 text-white"
              />
            </div>
          </div>
          {importFeedback && <p className="text-[#c4b5fd] bg-[#171a1d] p-2 rounded border border-[#32373d]">{importFeedback}</p>}
          <div className="flex justify-end gap-2">
            <ActionButton type="button" variant="neutral" onClick={() => setImportOpen(false)}>
              Close
            </ActionButton>
            <ActionButton type="submit" variant="green">
              Import Title
            </ActionButton>
          </div>
        </form>
      </Modal>
    </div>
  );
}
