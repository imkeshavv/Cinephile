"use client";
import React from "react";

export interface Column<T> {
  key: string;
  header: string;
  render: (row: T) => React.ReactNode;
}

export function DataTable<T extends { id?: number | string }>({
  columns,
  rows,
  emptyText = "No records found."
}: {
  columns: Column<T>[];
  rows: T[];
  emptyText?: string;
}) {
  return (
    <div className="overflow-x-auto bg-[#262a2e] border border-[#32373d] rounded">
      <table className="w-full text-left border-collapse text-xs">
        <thead>
          <tr className="bg-[#171a1d] border-b border-[#32373d] text-[#9ca3af]">
            {columns.map((col) => (
              <th key={col.key} className="px-3 py-2 font-medium">
                {col.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-[#32373d]">
          {rows.length === 0 ? (
            <tr>
              <td colSpan={columns.length} className="px-3 py-6 text-center text-[#9ca3af]">
                {emptyText}
              </td>
            </tr>
          ) : (
            rows.map((row, idx) => (
              <tr key={row.id ?? idx} className="hover:bg-[#2b3035]">
                {columns.map((col) => (
                  <td key={col.key} className="px-3 py-2 text-[#e5e7eb]">
                    {col.render(row)}
                  </td>
                ))}
              </tr>
            ))
          )}
        </tbody>
      </table>
    </div>
  );
}
