"use client";
import React, { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { ActionButton } from "@/components/ActionButton";

export default function ListsPage() {
  const [lists, setLists] = useState<any[]>([]);
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");

  const load = () => api.listCustomLists().then((r) => setLists(r.lists || []));
  useEffect(() => {
    load();
  }, []);

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    await api.createCustomList(name.trim(), desc.trim() || undefined);
    setName("");
    setDesc("");
    load();
  };

  return (
    <div className="space-y-4">
      <h1 className="text-base font-semibold text-white">Custom Lists</h1>
      <form onSubmit={create} className="grid grid-cols-1 md:grid-cols-[1fr_1fr_auto] gap-2 bg-[#262a2e] border border-[#32373d] rounded p-3">
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="New list name (e.g., Mind-Bending Sci-Fi)"
          className="bg-[#171a1d] border border-[#32373d] rounded px-2.5 py-1.5 text-xs text-white"
          required
        />
        <input
          value={desc}
          onChange={(e) => setDesc(e.target.value)}
          placeholder="Optional description"
          className="bg-[#171a1d] border border-[#32373d] rounded px-2.5 py-1.5 text-xs text-white"
        />
        <ActionButton type="submit" variant="purple">Create Custom List</ActionButton>
      </form>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        {lists.map((l) => (
          <div key={l.id} className="bg-[#262a2e] border border-[#32373d] rounded p-3 space-y-1">
            <div className="flex justify-between items-center">
              <h2 className="text-xs font-semibold text-white">{l.name}</h2>
              <span className="text-[11px] text-[#9ca3af]">{l.item_count} titles</span>
            </div>
            {l.description && <p className="text-[11px] text-[#9ca3af]">{l.description}</p>}
          </div>
        ))}
      </div>
    </div>
  );
}
