import React, { Suspense } from "react";
import SeriesDetailClient from "../detail/SeriesDetailClient";

export default function SeriesByIdPage({ params }: { params: { id: string } }) {
  return (
    <Suspense fallback={<div className="text-xs text-[#9ca3af]">Loading TV series details...</div>}>
      <SeriesDetailClient idProp={params.id} />
    </Suspense>
  );
}
