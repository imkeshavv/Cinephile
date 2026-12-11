import React, { Suspense } from "react";
import SeriesDetailClient from "./SeriesDetailClient";

export default function SeriesDetailPage() {
  return (
    <Suspense fallback={<div className="text-xs text-[#9ca3af]">Loading TV series details...</div>}>
      <SeriesDetailClient />
    </Suspense>
  );
}
