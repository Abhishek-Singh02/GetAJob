"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";

const EDITABLE_KEYS = ["profile", "matching", "sending", "accounts", "queue", "search_profiles", "linkedin", "scraping"];

export default function SettingsPage() {
  const qc = useQueryClient();
  const { data, isLoading, error } = useQuery({ queryKey: ["settings"], queryFn: api.settings });
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState("");

  useEffect(() => {
    if (editing && data) {
      setDraft(JSON.stringify(data.config[editing] ?? {}, null, 2));
    }
  }, [editing, data]);

  const save = useMutation({
    mutationFn: () => api.updateSetting(editing!, JSON.parse(draft)),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["settings"] });
      setEditing(null);
    },
  });

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Settings</h1>
      {isLoading && <p className="text-sm text-slate-500">Loading…</p>}
      {error && <p className="text-sm text-red-600">{(error as Error).message}</p>}

      <div className="space-y-3">
        {data &&
          EDITABLE_KEYS.filter((k) => k in data.config).map((key) => (
            <div key={key} className="rounded-lg border border-slate-200 bg-white p-4">
              <div className="flex items-center justify-between">
                <h2 className="font-medium">{key}</h2>
                <Button
                  size="sm"
                  variant={editing === key ? "ghost" : "outline"}
                  onClick={() => setEditing(editing === key ? null : key)}
                >
                  {editing === key ? "Cancel" : "Edit"}
                </Button>
              </div>

              {editing === key ? (
                <div className="mt-2 space-y-2">
                  <textarea
                    value={draft}
                    onChange={(e) => setDraft(e.target.value)}
                    rows={12}
                    className="w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-xs"
                  />
                  <div className="flex items-center gap-2">
                    <Button size="sm" onClick={() => save.mutate()} disabled={save.isPending}>
                      {save.isPending ? "Saving…" : "Save"}
                    </Button>
                    {save.error && <span className="text-xs text-red-600">{(save.error as Error).message}</span>}
                  </div>
                </div>
              ) : (
                <pre className="mt-2 overflow-x-auto rounded bg-slate-50 p-3 text-xs">
                  {JSON.stringify(data.config[key], null, 2)}
                </pre>
              )}
            </div>
          ))}
      </div>
    </div>
  );
}
