"use client";
import React, { useEffect, useState } from "react";
import { Shield, Trash2, UserCog } from "lucide-react";
import { api } from "@/lib/api";

export default function AdminDashboardPage() {
  const [users, setUsers] = useState<any[]>([]);
  const [search, setSearch] = useState("");
  const [roleFilter, setRoleFilter] = useState("all");
  const [error, setError] = useState("");
  const [confirmDelete, setConfirmDelete] = useState<any | null>(null);

  const load = async () => {
    setError("");
    try {
      const res = await api.adminListUsers(search || undefined, roleFilter !== "all" ? roleFilter : undefined);
      setUsers(res.users || []);
    } catch (e: any) {
      setError(e?.message || "Administrator access required.");
    }
  };

  useEffect(() => {
    load();
  }, [roleFilter]);

  const toggleRole = async (u: any) => {
    try {
      await api.adminUpdateUser(u.id, { role: u.role === "admin" ? "user" : "admin" });
      await load();
    } catch (e: any) {
      setError(e?.message || "Failed to update role.");
    }
  };

  const toggleActive = async (u: any) => {
    try {
      await api.adminUpdateUser(u.id, { is_active: !u.is_active });
      await load();
    } catch (e: any) {
      setError(e?.message || "Failed to update status.");
    }
  };

  const executeDelete = async () => {
    if (!confirmDelete) return;
    try {
      await api.adminDeleteUser(confirmDelete.id);
      setConfirmDelete(null);
      await load();
    } catch (e: any) {
      setError(e?.message || "Failed to delete account.");
      setConfirmDelete(null);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <div className="flex items-center gap-2">
          <Shield className="w-5 h-5 text-cyan-400" />
          <h1 className="text-lg font-semibold text-white">Admin User &amp; Subscription Dashboard</h1>
        </div>
        <div className="flex items-center gap-2">
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && load()}
            placeholder="Search username or email..."
            className="rounded bg-[#171a1d] border border-[#32373d] px-2.5 py-1.5 text-xs text-white"
          />
          <select
            value={roleFilter}
            onChange={(e) => setRoleFilter(e.target.value)}
            className="rounded bg-[#171a1d] border border-[#32373d] px-2 py-1.5 text-xs text-white"
          >
            <option value="all">All Roles</option>
            <option value="admin">Admins</option>
            <option value="user">Users</option>
          </select>
          <button
            type="button"
            onClick={load}
            className="px-3 py-1.5 rounded bg-cyan-600 hover:bg-cyan-500 text-xs font-medium text-white"
          >
            Search
          </button>
        </div>
      </div>

      {error && <div className="rounded bg-rose-950/60 border border-rose-500/40 px-3 py-2 text-xs text-rose-200">{error}</div>}

      <div className="overflow-x-auto rounded-lg border border-[#32373d] bg-[#1a1e24]">
        <table className="w-full text-left text-xs text-slate-200">
          <thead className="bg-[#111418] text-[11px] uppercase text-slate-400">
            <tr>
              <th className="px-3 py-2.5">Username</th>
              <th className="px-3 py-2.5">Email</th>
              <th className="px-3 py-2.5">Role</th>
              <th className="px-3 py-2.5">Status</th>
              <th className="px-3 py-2.5">Subscription</th>
              <th className="px-3 py-2.5">AI Access</th>
              <th className="px-3 py-2.5">Created</th>
              <th className="px-3 py-2.5 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#2b3037]">
            {users.map((u) => (
              <tr key={u.id} className="hover:bg-slate-900/50">
                <td className="px-3 py-2 font-medium text-white">{u.username}</td>
                <td className="px-3 py-2 text-slate-400">{u.email || "—"}</td>
                <td className="px-3 py-2">
                  <span className={`px-2 py-0.5 rounded text-[10px] uppercase ${u.role === "admin" ? "bg-cyan-500/20 text-cyan-300" : "bg-slate-700 text-slate-300"}`}>
                    {u.role}
                  </span>
                </td>
                <td className="px-3 py-2">{u.is_active ? "Active" : "Disabled"}</td>
                <td className="px-3 py-2">{u.role === "admin" ? "Admin Free" : u.subscription_status || "inactive"}</td>
                <td className="px-3 py-2">
                  <span className={u.ai_access ? "text-emerald-300" : "text-slate-500"}>{u.ai_access ? "Enabled" : "Locked"}</span>
                </td>
                <td className="px-3 py-2 text-slate-400">{(u.created_at || "").slice(0, 10)}</td>
                <td className="px-3 py-2 text-right space-x-1.5">
                  <button
                    type="button"
                    onClick={() => toggleRole(u)}
                    className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-[11px]"
                    title="Toggle Admin / User Role"
                  >
                    <UserCog className="w-3.5 h-3.5 inline" />
                  </button>
                  <button
                    type="button"
                    onClick={() => toggleActive(u)}
                    className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-[11px]"
                  >
                    {u.is_active ? "Disable" : "Enable"}
                  </button>
                  {u.role !== "admin" && (
                    <button
                      type="button"
                      onClick={() => setConfirmDelete(u)}
                      className="px-2 py-1 rounded bg-rose-900/60 hover:bg-rose-700 text-rose-200 text-[11px]"
                      title="Permanently Delete Account"
                    >
                      <Trash2 className="w-3.5 h-3.5 inline" />
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {confirmDelete && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <div className="max-w-sm w-full rounded-xl bg-[#1a1e24] border border-rose-500/40 p-5 space-y-3">
            <h2 className="text-sm font-semibold text-white">Permanently Delete Account?</h2>
            <p className="text-xs text-slate-300">
              Are you sure you want to permanently delete user <strong className="text-rose-300">{confirmDelete.username}</strong>? All associated library, watch history, and session records will be erased and cannot be recovered.
            </p>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setConfirmDelete(null)}
                className="px-3 py-1.5 rounded bg-slate-800 text-xs text-slate-200"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={executeDelete}
                className="px-3 py-1.5 rounded bg-rose-600 hover:bg-rose-500 text-xs font-semibold text-white"
              >
                Delete Permanently
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
