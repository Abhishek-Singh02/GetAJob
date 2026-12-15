"use client";

import { ColumnDef } from "@tanstack/react-table";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { api, Job } from "@/lib/api";
import { Badge, statusColor } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";

const STATUSES = ["", "new", "scored", "shortlisted", "applied", "ignored"];

export default function JobsPage() {
  const qc = useQueryClient();
  const [status, setStatus] = useState("");
  const [company, setCompany] = useState("");
  const [minScore, setMinScore] = useState("");
  const [selected, setSelected] = useState<Job | null>(null);

  const { data, isLoading, error } = useQuery({
    queryKey: ["jobs", status, company, minScore],
    queryFn: () =>
      api.jobs({
        status: status || undefined,
        company: company || undefined,
        min_score: minScore || undefined,
        limit: 200,
      }),
  });

  const update = useMutation({
    mutationFn: ({ id, patch }: { id: number; patch: Partial<Job> }) => api.updateJob(id, patch),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });

  const columns = useMemo<ColumnDef<Job, unknown>[]>(
    () => [
      {
        accessorKey: "score",
        header: "Score",
        cell: ({ row }) => (
          <span className="font-mono">{row.original.score ?? "–"}</span>
        ),
      },
      {
        accessorKey: "title",
        header: "Title",
        cell: ({ row }) => (
          <button className="text-left hover:underline" onClick={() => setSelected(row.original)}>
            {row.original.title || "(untitled)"}
          </button>
        ),
      },
      {
        accessorKey: "company_name",
        header: "Company",
        cell: ({ row }) => row.original.company_name || "–",
      },
      {
        accessorKey: "location",
        header: "Location",
        cell: ({ row }) => row.original.location || "–",
      },
      {
        accessorKey: "source",
        header: "Source",
        cell: ({ row }) => row.original.source || "–",
      },
      {
        accessorKey: "status",
        header: "Status",
        cell: ({ row }) => (
          <Badge color={statusColor(row.original.status)}>{row.original.status}</Badge>
        ),
      },
      {
        id: "actions",
        header: "Actions",
        enableSorting: false,
        cell: ({ row }) => (
          <div className="flex gap-1">
            <Button
              size="sm"
              variant="outline"
              disabled={update.isPending}
              onClick={() => update.mutate({ id: row.original.id, patch: { status: "shortlisted" } })}
            >
              Shortlist
            </Button>
            <Button
              size="sm"
              variant="ghost"
              disabled={update.isPending}
              onClick={() => update.mutate({ id: row.original.id, patch: { status: "ignored" } })}
            >
              Ignore
            </Button>
          </div>
        ),
      },
    ],
    [update],
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <h1 className="text-xl font-semibold">Jobs</h1>
        <div className="ml-auto flex flex-wrap items-end gap-2 text-sm">
          <label className="flex flex-col gap-1">
            <span className="text-xs text-slate-500">Status</span>
            <select
              value={status}
              onChange={(e) => setStatus(e.target.value)}
              className="rounded-md border border-slate-300 px-2 py-1"
            >
              {STATUSES.map((s) => (
                <option key={s} value={s}>
                  {s || "all"}
                </option>
              ))}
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
          <label className="flex flex-col gap-1">
            <span className="text-xs text-slate-500">Min score</span>
            <input
              value={minScore}
              onChange={(e) => setMinScore(e.target.value)}
              type="number"
              className="w-24 rounded-md border border-slate-300 px-2 py-1"
            />
          </label>
        </div>
      </div>

      {isLoading && <p className="text-sm text-slate-500">Loading…</p>}
      {error && <p className="text-sm text-red-600">{(error as Error).message}</p>}

      {data && (
        <DataTable
          columns={columns}
          data={data}
          emptyMessage="No jobs match these filters."
          initialSorting={[{ id: "score", desc: true }]}
        />
      )}

      {selected && (
        <div
          className="fixed inset-0 z-40 flex justify-end bg-black/30"
          onClick={() => setSelected(null)}
        >
          <div
            className="h-full w-full max-w-lg overflow-y-auto bg-white p-5 shadow-xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="text-lg font-semibold">{selected.title}</h2>
                <p className="text-sm text-slate-500">
                  {selected.company_name} · {selected.location || "–"}
                </p>
              </div>
              <Button variant="ghost" size="sm" onClick={() => setSelected(null)}>
                Close
              </Button>
            </div>

            <div className="mt-4 space-y-3 text-sm">
              <div className="flex flex-wrap gap-2">
                <Badge color={statusColor(selected.status)}>{selected.status}</Badge>
                {selected.resume_choice && <Badge color="purple">Resume {selected.resume_choice}</Badge>}
                {selected.role_family && <Badge color="blue">{selected.role_family}</Badge>}
              </div>

              {selected.score_reason && (
                <div>
                  <p className="text-xs font-medium uppercase text-slate-500">Why</p>
                  <p>{selected.score_reason}</p>
                </div>
              )}

              {selected.matched_keywords && selected.matched_keywords.length > 0 && (
                <div>
                  <p className="text-xs font-medium uppercase text-slate-500">Matched keywords</p>
                  <p>{selected.matched_keywords.join(", ")}</p>
                </div>
              )}

              <div className="flex gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    update.mutate({ id: selected.id, patch: { resume_choice: "A" } });
                    setSelected({ ...selected, resume_choice: "A" });
                  }}
                >
                  Use Resume A
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    update.mutate({ id: selected.id, patch: { resume_choice: "B" } });
                    setSelected({ ...selected, resume_choice: "B" });
                  }}
                >
                  Use Resume B
                </Button>
              </div>

              {selected.job_url && (
                <a
                  href={selected.job_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-block text-blue-600 hover:underline"
                >
                  Open job posting ↗
                </a>
              )}

              <div>
                <p className="text-xs font-medium uppercase text-slate-500">Description</p>
                <p className="whitespace-pre-wrap text-slate-700">{selected.description || "–"}</p>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
