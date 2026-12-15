"use client";

import { ColumnDef } from "@tanstack/react-table";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { api, EmailRecord } from "@/lib/api";
import { Badge, statusColor } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";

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

  const columns = useMemo<ColumnDef<EmailRecord, unknown>[]>(
    () => [
      {
        accessorKey: "id",
        header: "#",
        cell: ({ row }) => <span className="font-mono">{row.original.id}</span>,
      },
      {
        accessorKey: "account_label",
        header: "Acct",
        cell: ({ row }) => row.original.account_label,
      },
      {
        accessorKey: "kind",
        header: "Kind",
        cell: ({ row }) => row.original.kind,
      },
      {
        accessorKey: "subject",
        header: "Subject",
        cell: ({ row }) => (
          <span className="line-clamp-2">{row.original.subject}</span>
        ),
      },
      {
        accessorKey: "status",
        header: "Status",
        cell: ({ row }) => (
          <Badge color={statusColor(row.original.status)}>{row.original.status}</Badge>
        ),
      },
      {
        accessorKey: "error",
        header: "Error",
        cell: ({ row }) => (
          <span className="text-xs text-red-600">{row.original.error || ""}</span>
        ),
      },
      {
        accessorKey: "sent_at",
        header: "Sent at",
        cell: ({ row }) =>
          row.original.sent_at ? (
            <span className="text-xs text-slate-500">
              {new Date(row.original.sent_at).toLocaleString()}
            </span>
          ) : (
            <span className="text-xs text-slate-400">–</span>
          ),
      },
    ],
    [],
  );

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

      {emails.data && (
        <DataTable
          columns={columns}
          data={emails.data}
          emptyMessage="No emails yet."
          initialSorting={[{ id: "id", desc: true }]}
        />
      )}
    </div>
  );
}
