"use client";
import React from "react";

export interface DetailRow {
  label: string;
  value: string | number | null | undefined;
}

export function DetailsPanel({ title = "Details", rows }: { title?: string; rows: DetailRow[] }) {
  return (
    <div className="bg-[#262a2e] border border-[#32373d] rounded p-3 space-y-2">
      <h3 className="text-xs font-semibold uppercase tracking-wider text-[#9ca3af] border-b border-[#32373d] pb-1.5">
        {title}
      </h3>
      <dl className="space-y-1.5 text-xs">
        {rows.map((r) => (
          <div key={r.label} className="flex items-start justify-between gap-2">
            <dt className="text-[#9ca3af] shrink-0">{r.label}</dt>
            <dd className="text-[#e5e7eb] text-right font-medium">{r.value ?? "—"}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
