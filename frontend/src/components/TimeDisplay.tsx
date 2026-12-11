"use client";
import React, { useState } from "react";

type TimeUnit = "seconds" | "minutes" | "hours" | "days";
const UNITS: TimeUnit[] = ["hours", "days", "seconds", "minutes"];

export function formatDuration(seconds: number, unit: TimeUnit): string {
  const safe = Math.max(0, Number(seconds) || 0);
  switch (unit) {
    case "seconds":
      return `${safe.toLocaleString()}s`;
    case "minutes":
      return `${(safe / 60).toFixed(safe >= 60 ? 0 : 1)}m`;
    case "hours":
      return `${(safe / 3600).toFixed(1)}h`;
    case "days":
      return `${(safe / 86400).toFixed(2)}d`;
  }
}

export function TimeDisplay({
  seconds,
  defaultUnit = "hours",
  className = "",
  label,
}: {
  seconds: number;
  defaultUnit?: TimeUnit;
  className?: string;
  label?: string;
}) {
  const [unitIndex, setUnitIndex] = useState<number>(() => {
    const idx = UNITS.indexOf(defaultUnit);
    return idx >= 0 ? idx : 0;
  });
  const unit = UNITS[unitIndex];

  const cycle = () => setUnitIndex((i) => (i + 1) % UNITS.length);

  return (
    <button
      type="button"
      onClick={cycle}
      title="Click to cycle unit: Hours → Days → Seconds → Minutes"
      className={`inline-flex items-center gap-1.5 font-mono tabular-nums text-cyan-300 hover:text-cyan-200 transition-colors cursor-pointer select-none ${className}`}
    >
      {label && <span className="text-[11px] font-sans text-slate-400">{label}</span>}
      <span className="px-1.5 py-0.5 rounded bg-cyan-500/10 border border-cyan-500/25">
        {formatDuration(seconds, unit)}
      </span>
    </button>
  );
}
