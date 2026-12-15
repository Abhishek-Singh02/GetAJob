"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

export default function AccountsPage() {
  const qc = useQueryClient();
  const { data, isLoading, error } = useQuery({ queryKey: ["accounts"], queryFn: api.accounts });

  const update = useMutation({
    mutationFn: ({ label, patch }: { label: string; patch: Parameters<typeof api.updateAccount>[1] }) =>
      api.updateAccount(label, patch),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["accounts"] }),
  });

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Accounts</h1>

      {isLoading && <p className="text-sm text-slate-500">Loading…</p>}
      {error && <p className="text-sm text-red-600">{(error as Error).message}</p>}

      <div className="grid gap-4 sm:grid-cols-2">
        {data?.map((a) => (
          <div key={a.id} className="rounded-lg border border-slate-200 bg-white p-4">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-semibold">Account {a.label}</h2>
              <Badge color={a.paused ? "red" : "green"}>{a.paused ? "paused" : "active"}</Badge>
            </div>
            <p className="mt-1 text-sm text-slate-600">{a.address || "(address not set in .env)"}</p>
            <p className="text-sm text-slate-500">Role: {a.role || "–"}</p>
            <p className="text-sm text-slate-500">Sent total: {a.sent_total}</p>

            <label className="mt-3 block text-sm">
              <span className="text-xs font-medium uppercase text-slate-500">Daily cap override</span>
              <input
                type="number"
                defaultValue={a.daily_cap_override ?? ""}
                onBlur={(e) =>
                  update.mutate({
                    label: a.label,
                    patch: { daily_cap_override: e.target.value ? Number(e.target.value) : null },
                  })
                }
                className="mt-1 w-32 rounded-md border border-slate-300 px-2 py-1"
              />
            </label>

            {a.paused_reason && <p className="mt-2 text-xs text-red-600">Paused: {a.paused_reason}</p>}

            <div className="mt-3">
              <Button
                size="sm"
                variant={a.paused ? "default" : "danger"}
                disabled={update.isPending}
                onClick={() =>
                  update.mutate({
                    label: a.label,
                    patch: a.paused ? { paused: false, paused_reason: null } : { paused: true, paused_reason: "manual" },
                  })
                }
              >
                {a.paused ? "Resume" : "Pause"}
              </Button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
