"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/lib/api";
import { Badge, statusColor } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

export default function LogPage() {
  const qc = useQueryClient();
  const [status, setStatus] = useState("");

  const emails = useQuery({
    queryKey: ["emails", status],
    queryFn: () => api.emails({ status: status || undefined, limit: 200 }),
    refetchInterval: 5000,
  });

  const poll = useMutation({
    mutationFn: api.pollTracker,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["emails"] }),
  });

  const followups = useMutation({
    mutationFn: api.enqueueFollowups,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["emails"] }),
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-xl font-semibold">Log</h1>
        <div className="ml-auto flex items-center gap-2">
          <select
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            className="rounded-md border border-slate-300 px-2 py-1 text-sm"
          >
            <option value="">all statuses</option>
            {["queued", "sending", "sent", "failed", "bounced", "replied", "skipped"].map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
          <Button variant="outline" size="sm" onClick={() => poll.mutate()} disabled={poll.isPending}>
            {poll.isPending ? "Polling…" : "Poll inbox"}
          </Button>
          <Button variant="outline" size="sm" onClick={() => followups.mutate()} disabled={followups.isPending}>
            Enqueue follow-ups
          </Button>
        </div>
      </div>

      {poll.data && (
        <p className="text-xs text-slate-500">Tracker: {JSON.stringify(poll.data)}</p>
      )}
      {followups.data && (
        <p className="text-xs text-slate-500">Follow-ups enqueued: {followups.data.created}</p>
      )}
      {emails.error && <p className="text-sm text-red-600">{(emails.error as Error).message}</p>}

      <div className="overflow-hidden rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-left text-xs uppercase text-slate-500">
            <tr>
              <th className="px-3 py-2">#</th>
              <th className="px-3 py-2">Acct</th>
              <th className="px-3 py-2">Kind</th>
              <th className="px-3 py-2">Subject</th>
              <th className="px-3 py-2">Status</th>
              <th className="px-3 py-2">Error</th>
            </tr>
          </thead>
          <tbody>
            {emails.data?.map((e) => (
              <tr key={e.id} className="border-t border-slate-100">
                <td className="px-3 py-2 font-mono">{e.id}</td>
                <td className="px-3 py-2">{e.account_label}</td>
                <td className="px-3 py-2">{e.kind}</td>
                <td className="px-3 py-2">{e.subject}</td>
                <td className="px-3 py-2">
                  <Badge color={statusColor(e.status)}>{e.status}</Badge>
                </td>
                <td className="px-3 py-2 text-red-600">{e.error || ""}</td>
              </tr>
            ))}
            {emails.data && emails.data.length === 0 && (
              <tr>
                <td colSpan={6} className="px-3 py-6 text-center text-slate-500">
                  No emails yet.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
