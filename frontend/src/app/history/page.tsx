"use client";
import React, { useEffect, useState } from "react";
import { Upload } from "lucide-react";
import { api } from "@/lib/api";
import { ActionButton } from "@/components/ActionButton";
import { ViewingHistoryItem } from "@/components/ViewingHistoryItem";

export default function HistoryPage() {
  const [sessions, setSessions] = useState<any[]>([]);
  const [cmd, setCmd] = useState("");
  const [cmdMsg, setCmdMsg] = useState("");
  const [preview, setPreview] = useState<any>(null);

  const load = () => api.listHistory().then((r) => setSessions(r.sessions || []));
  useEffect(() => {
    load();
  }, []);

  const submitCommand = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!cmd.trim()) return;
    const res = await api.logNaturalCommand(cmd.trim());
    setCmdMsg(res.message || `Status: ${res.status}`);
    setCmd("");
    load();
  };

  const handleBulkUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const prev = await api.previewBulkImport(file);
    setPreview(prev);
  };

  const commitBulk = async () => {
    if (!preview?.job_id) return;
    const res = await api.commitBulkImport(preview.job_id);
    setCmdMsg(`Bulk import completed: ${res.imported} imported, ${res.skipped_duplicates} duplicates skipped.`);
    setPreview(null);
    load();
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div>
          <h1 className="text-base font-semibold text-white">Viewing History</h1>
          <p className="text-xs text-[#9ca3af]">
            Log viewing via natural language or import CSV/XLSX/JSON history with duplicate protection.
          </p>
        </div>
        <label className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#262a2e] border border-[#32373d] text-xs cursor-pointer hover:border-[#7c3aed]">
          <Upload className="w-3.5 h-3.5 text-[#a78bfa]" />
          <span>Bulk Import (CSV / XLSX / JSON)</span>
          <input type="file" accept=".csv,.xlsx,.json" onChange={handleBulkUpload} className="hidden" />
        </label>
      </div>

      <form onSubmit={submitCommand} className="flex gap-2 bg-[#262a2e] border border-[#32373d] rounded p-2.5">
        <input
          value={cmd}
          onChange={(e) => setCmd(e.target.value)}
          placeholder='e.g. "I watched Inception yesterday" or "I watched 40 minutes of Interstellar"'
          className="flex-1 bg-[#171a1d] border border-[#32373d] rounded px-2.5 py-1.5 text-xs text-white"
        />
        <ActionButton type="submit" variant="green">Log Viewing</ActionButton>
      </form>

      {cmdMsg && <p className="text-xs text-[#c4b5fd] bg-[#262a2e] border border-[#32373d] rounded p-2.5">{cmdMsg}</p>}

      {preview && (
        <div className="bg-[#262a2e] border border-[#7c3aed] rounded p-3 space-y-2 text-xs">
          <div className="flex items-center justify-between">
            <strong>Import Preview: {preview.filename}</strong>
            <div className="flex gap-2">
              <ActionButton variant="neutral" onClick={() => setPreview(null)}>Cancel</ActionButton>
              <ActionButton variant="green" onClick={commitBulk}>Commit Safe Import</ActionButton>
            </div>
          </div>
          <p className="text-[#9ca3af]">
            Total rows: {preview.total_items} • Duplicates detected: {preview.duplicate_count} • Ambiguous: {preview.ambiguous_count} • Errors: {preview.error_count}
          </p>
        </div>
      )}

      <div className="space-y-2">
        {sessions.map((s) => (
          <ViewingHistoryItem key={s.id} session={s} />
        ))}
        {sessions.length === 0 && (
          <p className="text-xs text-[#9ca3af] bg-[#262a2e] border border-[#32373d] rounded p-4">
            No viewing sessions recorded yet.
          </p>
        )}
      </div>
    </div>
  );
}
