import React, { Suspense } from "react";
import MovieDetailClient from "../detail/MovieDetailClient";

export default function MovieByIdPage({ params }: { params: { id: string } }) {
  return (
    <Suspense fallback={<div className="text-xs text-[#9ca3af]">Loading movie details...</div>}>
      <MovieDetailClient idProp={params.id} />
    </Suspense>
  );
}
