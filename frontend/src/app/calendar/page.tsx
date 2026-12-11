"use client";
import React, { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { api } from "@/lib/api";
import { ActionButton } from "@/components/ActionButton";

export default function CalendarPage() {
  const [days, setDays] = useState<any[]>([]);
  const [refreshMsg, setRefreshMsg] = useState("");

  useEffect(() => {
    api.getAnalytics().then((r) => setDays(r.activity_calendar || []));
  }, []);

  const checkUpcoming = async () => {
    const res = await api.explicitRefresh({ check_type: "new_seasons", region: "IN" });
    setRefreshMsg(res.message || "Explicit check completed.");
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <div>
          <h1 className="text-base font-semibold text-white">Viewing Activity Calendar</h1>
          <p className="text-xs text-[#9ca3af]">
            Upcoming checks run only when explicitly requested (zero silent background monitoring).
          </p>
        </div>
        <ActionButton variant="orange" onClick={checkUpcoming}>
          <RefreshCw className="w-3.5 h-3.5" /> Explicit Check for New Seasons
        </ActionButton>
      </div>
      {refreshMsg && <p className="text-xs text-[#fdba74] bg-[#262a2e] border border-[#32373d] rounded p-2.5">{refreshMsg}</p>}
      <div className="bg-[#262a2e] border border-[#32373d] rounded p-3 space-y-2">
        <h2 className="text-xs font-semibold text-[#e5e7eb]">Logged Viewing Days</h2>
        {days.length === 0 ? (
          <p className="text-xs text-[#9ca3af]">No viewing activity logged yet.</p>
        ) : (
          <div className="flex flex-wrap gap-2">
            {days.map((d) => (
              <div key={d.date} className="px-2.5 py-1.5 rounded bg-[#171a1d] border border-[#32373d] text-xs">
                <span className="font-mono text-white">{d.date}</span>
                <span className="text-[#4ade80] ml-2">{d.sessions} session(s)</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
