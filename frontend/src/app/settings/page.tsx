"use client";
import React, { useEffect, useState } from "react";
import { Database } from "lucide-react";
import { api } from "@/lib/api";
import { ActionButton } from "@/components/ActionButton";

export default function SettingsPage() {
  const [providers, setProviders] = useState<Record<string, any>>({});
  const [backups, setBackups] = useState<any[]>([]);
  const [msg, setMsg] = useState("");

  const load = () => {
    api.getProviders().then((r) => setProviders(r.providers || {}));
    api.listBackups().then((r) => setBackups(r.backups || []));
  };
  useEffect(() => {
    load();
  }, []);

  const runBackup = async () => {
    const res = await api.createBackup();
    setMsg(`Backup saved: ${res.backup_file} (${res.size_bytes} bytes)`);
    load();
  };

  return (
    <div className="space-y-4">
      <h1 className="text-base font-semibold text-white">Settings & Integrations</h1>

      <section className="bg-[#262a2e] border border-[#32373d] rounded p-4 space-y-2">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-[#9ca3af]">External Provider Status</h2>
        <div className="divide-y divide-[#32373d] text-xs">
          {Object.entries(providers).map(([key, info]) => (
            <div key={key} className="py-2 flex items-center justify-between gap-2">
              <div>
                <div className="font-semibold text-white uppercase">{key}</div>
                <div className="text-[11px] text-[#9ca3af]">{info.role} • Env: <code className="text-[#c4b5fd]">{info.env_var}</code></div>
              </div>
              <span
                className={`px-2 py-0.5 rounded text-[11px] font-medium ${
                  info.configured ? "bg-[#16a34a]/20 text-[#4ade80]" : "bg-[#ea580c]/20 text-[#fdba74]"
                }`}
              >
                {info.configured ? "Configured" : "Not Configured"}
              </span>
            </div>
          ))}
        </div>
      </section>

      <section className="bg-[#262a2e] border border-[#32373d] rounded p-4 space-y-3 text-xs">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold uppercase tracking-wider text-[#9ca3af]">Database Backups</h2>
          <ActionButton variant="green" onClick={runBackup}>
            <Database className="w-3.5 h-3.5" /> Create Snapshot Backup
          </ActionButton>
        </div>
        {msg && <p className="text-[#4ade80]">{msg}</p>}
        <div className="space-y-1">
          {backups.map((b) => (
            <div key={b.filename} className="flex justify-between py-1 border-b border-[#32373d] text-[#d1d5db]">
              <span className="font-mono">{b.filename}</span>
              <span className="text-[#9ca3af]">{b.size_bytes} bytes</span>
            </div>
          ))}
          {backups.length === 0 && <p className="text-[#9ca3af]">No backups created yet.</p>}
        </div>
      </section>
    </div>
  );
}
