"use client";
import React, { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { AIChatPanel } from "@/components/AIChatPanel";
import { DataTable } from "@/components/DataTable";

export default function AgentPage() {
  const [actions, setActions] = useState<any[]>([]);
  useEffect(() => {
    api.getAgentActions().then((r) => setActions(r.actions || []));
  }, []);

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-base font-semibold text-white">Cinephile AI Agent</h1>
        <p className="text-xs text-[#9ca3af]">
          Project-scoped command agent with text/voice input, real backend tool calling, and destructive action confirmations.
        </p>
      </div>

      <AIChatPanel />

      <section className="space-y-2">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-[#9ca3af]">Agent Activity Audit Log</h2>
        <DataTable
          rows={actions}
          columns={[
            { key: "action", header: "Action", render: (a) => <span className="font-mono text-[#a78bfa]">{a.action_name}</span> },
            { key: "status", header: "Status", render: (a) => a.status },
            { key: "summary", header: "Result", render: (a) => a.result_summary || "—" },
            { key: "time", header: "Timestamp", render: (a) => a.created_at }
          ]}
        />
      </section>
    </div>
  );
}
