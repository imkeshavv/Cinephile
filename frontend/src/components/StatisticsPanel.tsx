"use client";
import React from "react";

export function StatisticsPanel({
  title,
  items
}: {
  title: string;
  items: { label: string; value: number; suffix?: string }[];
}) {
  const maxVal = Math.max(1, ...items.map((i) => i.value));
  return (
    <div className="bg-[#262a2e] border border-[#32373d] rounded p-3 space-y-2.5">
      <h3 className="text-xs font-semibold text-[#e5e7eb]">{title}</h3>
      {items.length === 0 ? (
        <p className="text-xs text-[#9ca3af]">No recorded data yet.</p>
      ) : (
        <div className="space-y-2">
          {items.map((it) => (
            <div key={it.label} className="space-y-1">
              <div className="flex justify-between text-[11px]">
                <span className="text-[#d1d5db] truncate">{it.label}</span>
                <span className="text-[#9ca3af] font-mono">
                  {it.value}
                  {it.suffix || ""}
                </span>
              </div>
              <div className="h-1.5 bg-[#171a1d] rounded overflow-hidden">
                <div
                  className="h-full bg-[#7c3aed]"
                  style={{ width: `${Math.max(4, (it.value / maxVal) * 100)}%` }}
                />
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
