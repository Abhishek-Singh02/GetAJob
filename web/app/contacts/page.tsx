"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/lib/api";
import { Badge, statusColor } from "@/components/ui/badge";

export default function ContactsPage() {
  const [status, setStatus] = useState("");
  const [validOnly, setValidOnly] = useState(false);
  const [company, setCompany] = useState("");

  const { data, isLoading, error } = useQuery({
    queryKey: ["contacts", status, validOnly, company],
    queryFn: () =>
      api.contacts({
        status: status || undefined,
        valid: validOnly ? true : undefined,
        company: company || undefined,
      }),
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <h1 className="text-xl font-semibold">Contacts</h1>
        <div className="ml-auto flex flex-wrap items-end gap-2 text-sm">
          <label className="flex flex-col gap-1">
            <span className="text-xs text-slate-500">Status</span>
            <select
              value={status}
              onChange={(e) => setStatus(e.target.value)}
              className="rounded-md border border-slate-300 px-2 py-1"
            >
              <option value="">all</option>
              <option value="new">new</option>
              <option value="queued">queued</option>
              <option value="sent">sent</option>
              <option value="replied">replied</option>
              <option value="bounced">bounced</option>
              <option value="suppressed">suppressed</option>
            </select>
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-xs text-slate-500">Company</span>
            <input
              value={company}
              onChange={(e) => setCompany(e.target.value)}
              placeholder="filter…"
              className="rounded-md border border-slate-300 px-2 py-1"
            />
          </label>
          <label className="flex items-center gap-2 pb-1">
            <input type="checkbox" checked={validOnly} onChange={(e) => setValidOnly(e.target.checked)} />
            <span className="text-sm">Valid only</span>
          </label>
        </div>
      </div>

      {isLoading && <p className="text-sm text-slate-500">Loading…</p>}
      {error && <p className="text-sm text-red-600">{(error as Error).message}</p>}

      {data && (
        <div className="overflow-hidden rounded-lg border border-slate-200 bg-white">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs uppercase text-slate-500">
              <tr>
                <th className="px-3 py-2">Name</th>
                <th className="px-3 py-2">Email</th>
                <th className="px-3 py-2">Company</th>
                <th className="px-3 py-2">Valid</th>
                <th className="px-3 py-2">MX</th>
                <th className="px-3 py-2">Account</th>
                <th className="px-3 py-2">Status</th>
              </tr>
            </thead>
            <tbody>
              {data.map((c) => (
                <tr key={c.id} className="border-t border-slate-100">
                  <td className="px-3 py-2">{c.name || "–"}</td>
                  <td className="px-3 py-2">{c.email}</td>
                  <td className="px-3 py-2">{c.company_name || "–"}</td>
                  <td className="px-3 py-2">
                    <Badge color={c.email_valid ? "green" : "red"}>{c.email_valid ? "yes" : "no"}</Badge>
                  </td>
                  <td className="px-3 py-2">
                    <Badge color={c.mx_ok ? "green" : "amber"}>{c.mx_ok ? "ok" : "fail"}</Badge>
                  </td>
                  <td className="px-3 py-2">{c.assigned_account || "–"}</td>
                  <td className="px-3 py-2">
                    <Badge color={statusColor(c.status)}>{c.status}</Badge>
                  </td>
                </tr>
              ))}
              {data.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-3 py-6 text-center text-slate-500">
                    No contacts. Import an HR sheet from the backend to populate.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
