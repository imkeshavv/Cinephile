import React, { Suspense } from "react";
import MovieDetailClient from "./MovieDetailClient";

export default function MovieDetailPage() {
  return (
    <Suspense fallback={<div className="text-xs text-[#9ca3af]">Loading movie details...</div>}>
      <MovieDetailClient />
    </Suspense>
  );
}
