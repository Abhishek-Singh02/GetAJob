"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, QueueItem } from "@/lib/api";
import { Badge, statusColor } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

export default function TodayPage() {
  const qc = useQueryClient();
  const [preview, setPreview] = useState<QueueItem[] | null>(null);
  const [skipped, setSkipped] = useState<Record<string, number>>({});
  const [hidden, setHidden] = useState<Set<number>>(new Set());

  const accounts = useQuery({ queryKey: ["accounts"], queryFn: api.accounts });
  const run = useQuery({
    queryKey: ["run"],
    queryFn: async () => {
      try {
        return await api.currentRun();
      } catch {
        return null;
      }
    },
    refetchInterval: 5000,
  });

  const build = useMutation({
    mutationFn: api.buildQueue,
    onSuccess: (res) => {
      setPreview(res.created);
      setSkipped(res.skipped);
      setHidden(new Set());
      qc.invalidateQueries({ queryKey: ["emails"] });
    },
  });

  const start = useMutation({
    mutationFn: api.startRun,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["run"] });
      qc.invalidateQueries({ queryKey: ["accounts"] });
    },
  });

  const stop = useMutation({
    mutationFn: api.stopRun,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["run"] }),
  });

  const skipEmail = useMutation({
    mutationFn: (id: number) => api.updateEmail(id, { skip: true }),
    onSuccess: (_d, id) => setHidden((prev) => new Set(prev).add(id)),
  });

  const activeRun = Boolean(run.data && ["running", "stopping"].includes(run.data.status));

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-xl font-semibold">Today</h1>
        <div className="ml-auto flex gap-2">
          <Button variant="outline" onClick={() => build.mutate()} disabled={build.isPending}>
            {build.isPending ? "Building…" : "Build queue"}
          </Button>
          <Button onClick={() => start.mutate()} disabled={start.isPending || activeRun}>
            Start today&apos;s run
          </Button>
          <Button variant="danger" onClick={() => stop.mutate()} disabled={!activeRun}>
            Stop
          </Button>
        </div>
      </div>

      {run.data && (
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="flex items-center gap-3">
            <span className="text-sm font-medium">Run #{run.data.id}</span>
            <Badge color={statusColor(run.data.status)}>{run.data.status}</Badge>
            <span className="text-sm text-slate-600">sent {run.data.sent_count}</span>
            <span className="text-sm text-slate-600">failed {run.data.failed_count}</span>
          </div>
          {run.data.pause_reason && (
            <p className="mt-1 text-sm text-red-600">Paused: {run.data.pause_reason}</p>
          )}
        </div>
      )}

      {accounts.data && (
        <div className="grid gap-3 sm:grid-cols-2">
          {accounts.data.map((a) => (
            <div key={a.id} className="rounded-lg border border-slate-200 bg-white p-3">
              <div className="flex items-center justify-between">
                <span className="font-medium">Account {a.label}</span>
                <Badge color={a.paused ? "red" : "green"}>{a.paused ? "paused" : "active"}</Badge>
              </div>
              <p className="text-sm text-slate-500">
                sent total {a.sent_total}
                {a.daily_cap_override ? ` · cap ${a.daily_cap_override}` : ""}
              </p>
            </div>
          ))}
        </div>
      )}

      {exception(build.error) && <p className="text-sm text-red-600">{exception(build.error)}</p>}
      {exception(start.error) && <p className="text-sm text-red-600">{exception(start.error)}</p>}

      {preview && (
        <div className="space-y-2">
          <div className="flex items-center gap-3">
            <h2 className="font-medium">Queue preview</h2>
            <span className="text-sm text-slate-500">
              {preview.filter((p) => !hidden.has(p.email_id)).length} ready
            </span>
            {Object.keys(skipped).length > 0 && (
              <span className="text-xs text-slate-400">
                skipped:{" "}
                {Object.entries(skipped)
                  .map(([k, v]) => `${k} (${v})`)
                  .join(", ")}
              </span>
            )}
          </div>
          <div className="overflow-hidden rounded-lg border border-slate-200 bg-white">
            <table className="w-full text-sm">
              <thead className="bg-slate-50 text-left text-xs uppercase text-slate-500">
                <tr>
                  <th className="px-3 py-2">Acct</th>
                  <th className="px-3 py-2">To</th>
                  <th className="px-3 py-2">Company</th>
                  <th className="px-3 py-2">Kind</th>
                  <th className="px-3 py-2">Subject</th>
                  <th className="px-3 py-2"></th>
                </tr>
              </thead>
              <tbody>
                {preview.map((item) => (
                  <tr
                    key={item.email_id}
                    className={`border-t border-slate-100 ${hidden.has(item.email_id) ? "opacity-40 line-through" : ""}`}
                  >
                    <td className="px-3 py-2">
                      <Badge color={item.account === "A" ? "blue" : "purple"}>{item.account}</Badge>
                    </td>
                    <td className="px-3 py-2">{item.contact_email}</td>
                    <td className="px-3 py-2">{item.company || "–"}</td>
                    <td className="px-3 py-2">{item.kind}</td>
                    <td className="px-3 py-2">{item.subject}</td>
                    <td className="px-3 py-2 text-right">
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={hidden.has(item.email_id) || skipEmail.isPending}
                        onClick={() => skipEmail.mutate(item.email_id)}
                      >
                        Skip
                      </Button>
                    </td>
                  </tr>
                ))}
                {preview.length === 0 && (
                  <tr>
                    <td colSpan={6} className="px-3 py-6 text-center text-slate-500">
                      Nothing to send right now.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

function exception(err: unknown): string | null {
  if (!err) return null;
  return err instanceof Error ? err.message : String(err);
}
