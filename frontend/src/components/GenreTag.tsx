"use client";
import React from "react";

interface GenreTagProps {
  name: string;
  colorHex?: string;
}

export function GenreTag({ name, colorHex = "#4b5563" }: GenreTagProps) {
  return (
    <span
      className="inline-flex items-center px-2 py-0.5 rounded text-[11px] font-medium text-white/95"
      style={{ backgroundColor: colorHex }}
    >
      {name}
    </span>
  );
}
