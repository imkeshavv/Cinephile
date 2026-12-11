"use client";
import React from "react";

const STATUS_STYLES: Record<string, string> = {
  watched: "bg-[#16a34a]/20 text-[#4ade80] border-[#16a34a]/40",
  watching: "bg-[#7c3aed]/20 text-[#c4b5fd] border-[#7c3aed]/40",
  plan_to_watch: "bg-[#374151]/50 text-[#d1d5db] border-[#4b5563]",
  watchlist: "bg-[#ea580c]/20 text-[#fdba74] border-[#ea580c]/40",
  on_hold: "bg-[#ca8a04]/20 text-[#fde047] border-[#ca8a04]/40",
  dropped: "bg-[#dc2626]/20 text-[#fca5a5] border-[#dc2626]/40"
};

export function StatusBadge({ status }: { status: string }) {
  const cls = STATUS_STYLES[status] || STATUS_STYLES.plan_to_watch;
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded border text-[11px] font-medium capitalize ${cls}`}>
      {status.replace(/_/g, " ")}
    </span>
  );
}
