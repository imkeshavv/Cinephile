"use client";
import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  BarChart3,
  Bot,
  Bookmark,
  Calendar,
  Clapperboard,
  Clock,
  Dna,
  FileText,
  Film,
  GitBranch,
  History,
  Home,
  Layers,
  List,
  LogOut,
  Settings,
  Sparkles,
  Tv
} from "lucide-react";
import { api, clearStoredSession } from "@/lib/api";

const PRIMARY_NAV = [
  { href: "/", label: "Home", icon: Home, guestAllowed: true },
  { href: "/movies", label: "Movies", icon: Film, guestAllowed: true },
  { href: "/tv", label: "Web Series & TV", icon: Tv, guestAllowed: true },
  { href: "/seasons", label: "TV Seasons", icon: Layers, guestAllowed: true },
  { href: "/anime", label: "Anime", icon: Clapperboard, guestAllowed: true },
  { href: "/watchlist", label: "Watchlist", icon: Bookmark, guestAllowed: false },
  { href: "/pending", label: "Pending", icon: Clock, guestAllowed: false },
  { href: "/recommendations", label: "Recommendations", icon: Sparkles, guestAllowed: false },
  { href: "/franchises", label: "Franchises", icon: GitBranch, guestAllowed: true },
  { href: "/history", label: "Rewatch History", icon: History, guestAllowed: true }
];

const SECONDARY_NAV = [
  { href: "/statistics", label: "Analytics", icon: BarChart3, guestAllowed: true },
  { href: "/lists", label: "Lists", icon: List, guestAllowed: false },
  { href: "/calendar", label: "Calendar", icon: Calendar, guestAllowed: false },
  { href: "/dna", label: "Cinema DNA", icon: Dna, guestAllowed: true },
  { href: "/agent", label: "ORBIT AI", icon: Bot, guestAllowed: false, requiresAi: true },
  { href: "/subscription", label: "Subscription", icon: Sparkles, guestAllowed: false },
  { href: "/admin", label: "Admin Users", icon: Settings, guestAllowed: false, adminOnly: true },
  { href: "/reports", label: "Reports", icon: FileText, guestAllowed: false },
  { href: "/settings", label: "Settings", icon: Settings, guestAllowed: false, adminOnly: true }
];

export function Sidebar({
  onNavigate,
  role = "user",
  displayName = "User",
  hasOrbitAccess = false,
}: {
  onNavigate?: () => void;
  role?: "admin" | "user" | "guest";
  displayName?: string;
  hasOrbitAccess?: boolean;
}) {
  const pathname = usePathname();
  const isGuest = role === "guest";

  const handleLogout = () => {
    if (!isGuest) {
      api.voiceShutdown().catch(() => {});
    }
    api.logout().catch(() => {});
    clearStoredSession();
    onNavigate?.();
  };

  const renderItem = (item: { href: string; label: string; icon: any; guestAllowed: boolean; adminOnly?: boolean; requiresAi?: boolean }) => {
    if (isGuest && !item.guestAllowed) return null;
    if (item.adminOnly && role !== "admin") return null;
    if (item.requiresAi && !hasOrbitAccess) return null;
    const baseHref = item.href.split("?")[0];
    const active = baseHref === "/" ? pathname === "/" : pathname.startsWith(baseHref);
    const Icon = item.icon;
    return (
      <Link
        key={item.label}
        href={item.href}
        onClick={onNavigate}
        className={`flex items-center gap-2.5 px-2.5 py-1.5 rounded-lg text-xs transition-all ${
          active
            ? "bg-cyan-500/15 text-cyan-200 border border-cyan-400/30 font-medium"
            : "text-slate-400 hover:bg-slate-800/60 hover:text-slate-100 border border-transparent"
        }`}
      >
        <Icon className={`w-3.5 h-3.5 shrink-0 ${active ? "text-cyan-400" : ""}`} />
        <span className="truncate">{item.label}</span>
      </Link>
    );
  };

  return (
    <aside className="w-56 shrink-0 bg-[#070d1b]/95 border-r border-cyan-500/15 flex flex-col h-screen sticky top-0 select-none backdrop-blur-md">
      <div className="px-3.5 py-3 border-b border-cyan-500/15 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <div className="w-5 h-5 rounded-full border border-cyan-400/60 flex items-center justify-center bg-cyan-500/10">
            <Sparkles className="w-3 h-3 text-cyan-300" />
          </div>
          <span className="text-sm font-bold tracking-wider text-white">ORBIT</span>
        </div>
        <span
          className={`text-[10px] px-1.5 py-0.5 rounded border ${
            isGuest
              ? "bg-blue-500/15 text-blue-300 border-blue-400/30"
              : role === "admin"
              ? "bg-cyan-500/15 text-cyan-300 border-cyan-400/30"
              : hasOrbitAccess
              ? "bg-emerald-500/15 text-emerald-300 border-emerald-400/30"
              : "bg-slate-700/40 text-slate-300 border-slate-500/30"
          }`}
        >
          {isGuest ? "GUEST" : role === "admin" ? "ADMIN" : hasOrbitAccess ? "PRO" : "FREE"}
        </span>
      </div>

      <nav className="flex-1 overflow-y-auto px-2 py-2.5 space-y-0.5">
        {PRIMARY_NAV.map(renderItem)}
        <div className="my-2 border-t border-cyan-500/15" />
        {SECONDARY_NAV.map(renderItem)}
      </nav>

      <div className="p-2.5 border-t border-cyan-500/15 space-y-1.5">
        <div className="px-2 text-[11px] text-slate-400 truncate">
          Signed in as <span className="text-cyan-300 font-medium">{displayName}</span>
        </div>
        <button
          type="button"
          onClick={handleLogout}
          className="w-full flex items-center gap-2.5 px-2.5 py-1.5 rounded-lg text-xs text-slate-400 hover:bg-rose-500/15 hover:text-rose-300 transition-colors"
        >
          <LogOut className="w-3.5 h-3.5" />
          <span>Sign Out</span>
        </button>
      </div>
    </aside>
  );
}
