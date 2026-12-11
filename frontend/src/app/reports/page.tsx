"use client";
import React, { useEffect, useState } from "react";
import { Download, FileText } from "lucide-react";
import { api } from "@/lib/api";
import { ActionButton } from "@/components/ActionButton";
import { DataTable } from "@/components/DataTable";

export default function ReportsPage() {
  const [exportsList, setExportsList] = useState<any[]>([]);
  const [reportType, setReportType] = useState("watched_movies");
  const [pageSize, setPageSize] = useState("A4");
  const [year, setYear] = useState("");
  const [includeRatings, setIncludeRatings] = useState(true);
  const [includeReviews, setIncludeReviews] = useState(false);
  const [includePosters, setIncludePosters] = useState(false);
  const [msg, setMsg] = useState("");
  const [errMsg, setErrMsg] = useState("");

  const load = () => api.listPdfExports().then((r) => setExportsList(r.exports || [])).catch((e) => setErrMsg(e.message));
  useEffect(() => {
    load();
  }, []);

  const exportExcel = async () => {
    setErrMsg("");
    setMsg("Generating 9-sheet Excel workbook...");
    try {
      const res = await api.generateExcel();
      await api.downloadBlob(res.download_url, res.filename);
      setMsg(`Downloaded Excel workbook: ${res.filename}`);
    } catch (e: any) {
      setMsg("");
      setErrMsg(e.message || "Excel export failed.");
    }
  };

  const generate = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrMsg("");
    setMsg("Generating PDF...");
    try {
      const res = await api.generatePdf({
        report_type: reportType,
        page_size: pageSize,
        year: year ? Number(year) : undefined,
        include_ratings: includeRatings,
        include_reviews: includeReviews,
        include_posters: includePosters,
        include_private_notes: false
      });
      await api.downloadBlob(res.download_url, res.filename);
      setMsg(`Generated & downloaded ${res.filename} (${res.item_count} titles).`);
      load();
    } catch (e: any) {
      setMsg("");
      setErrMsg(e.message || "PDF export failed.");
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <h1 className="text-base font-bold text-white">ORBIT Reports (PDF & Excel)</h1>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={exportExcel}
            className="px-3 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-semibold inline-flex items-center gap-1.5"
          >
            <Download className="w-3.5 h-3.5" /> Export 9-Sheet Excel (.xlsx)
          </button>
        </div>
      </div>
      {errMsg && <div className="rounded-lg bg-rose-950/60 border border-rose-500/40 px-3 py-2 text-xs text-rose-200">{errMsg}</div>}

      <form onSubmit={generate} className="bg-[#262a2e] border border-[#32373d] rounded p-4 space-y-3 text-xs">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <div>
            <label className="block text-[#9ca3af] mb-1">Report Scope</label>
            <select
              value={reportType}
              onChange={(e) => setReportType(e.target.value)}
              className="w-full bg-[#171a1d] border border-[#32373d] rounded px-2.5 py-1.5 text-white"
            >
              <option value="watched_movies">Watched Movies (Excludes Unwatched)</option>
              <option value="watched_series">Watched Series</option>
              <option value="complete_history">Complete Cinema History</option>
              <option value="favorite_movies">Favorite Movies</option>
              <option value="favorite_series">Favorite Series</option>
            </select>
          </div>
          <div>
            <label className="block text-[#9ca3af] mb-1">Page Size</label>
            <select
              value={pageSize}
              onChange={(e) => setPageSize(e.target.value)}
              className="w-full bg-[#171a1d] border border-[#32373d] rounded px-2.5 py-1.5 text-white"
            >
              <option value="A4">A4 (Default)</option>
              <option value="Letter">US Letter</option>
            </select>
          </div>
          <div>
            <label className="block text-[#9ca3af] mb-1">Filter Year (Optional)</label>
            <input
              value={year}
              onChange={(e) => setYear(e.target.value)}
              placeholder="e.g. 2025"
              className="w-full bg-[#171a1d] border border-[#32373d] rounded px-2.5 py-1.5 text-white"
            />
          </div>
        </div>

        <div className="flex flex-wrap gap-4 text-[#d1d5db]">
          <label className="flex items-center gap-1.5">
            <input type="checkbox" checked={includeRatings} onChange={(e) => setIncludeRatings(e.target.checked)} />
            Include ratings
          </label>
          <label className="flex items-center gap-1.5">
            <input type="checkbox" checked={includeReviews} onChange={(e) => setIncludeReviews(e.target.checked)} />
            Include reviews
          </label>
          <label className="flex items-center gap-1.5">
            <input type="checkbox" checked={includePosters} onChange={(e) => setIncludePosters(e.target.checked)} />
            Include posters
          </label>
          <span className="text-[#9ca3af]">(Private notes excluded by default)</span>
        </div>

        <div className="flex items-center gap-3">
          <ActionButton type="submit" variant="purple">
            <FileText className="w-3.5 h-3.5" /> Generate PDF Report
          </ActionButton>
          {msg && <span className="text-[#4ade80]">{msg}</span>}
        </div>
      </form>

      <DataTable
        rows={exportsList}
        columns={[
          { key: "title", header: "Report", render: (r) => r.title },
          { key: "type", header: "Scope", render: (r) => r.report_type },
          { key: "size", header: "Page", render: (r) => r.page_size },
          { key: "items", header: "Titles", render: (r) => r.item_count },
          { key: "date", header: "Created", render: (r) => r.created_at },
          {
            key: "dl",
            header: "Download",
            render: (r) => (
              <button
                type="button"
                onClick={() => api.downloadBlob(`/api/reports/${r.id}/download`, `${r.report_type}_${r.id}.pdf`).catch((e) => setErrMsg(e.message))}
                className="inline-flex items-center gap-1 text-cyan-300 hover:underline"
              >
                <Download className="w-3.5 h-3.5" /> PDF
              </button>
            )
          }
        ]}
      />
    </div>
  );
}
