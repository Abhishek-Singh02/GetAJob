"use client";

import { ColumnDef } from "@tanstack/react-table";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { AlertTriangle, Loader2, Play, Square } from "lucide-react";
import { api, Job, ScoringStatus } from "@/lib/api";
import { Badge, statusColor } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";

const STATUSES = ["", "new", "scored", "shortlisted", "applied", "ignored"];

const REASON_LABELS: Record<string, string> = {
  location: "Outside target locations",
  role: "Title outside target role families",
  salary: "Salary below target band",
  keywords: "Too few profile keyword hits",
  profiles: "Resume profiles missing",
  error: "Errors",
};

export default function JobsPage() {
  const qc = useQueryClient();
  const [status, setStatus] = useState("");
  const [company, setCompany] = useState("");
  const [minScore, setMinScore] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);
  const [selected, setSelected] = useState<Job | null>(null);

  const PAGE_SIZE_OPTIONS = [25, 50, 100];

  const filters = useMemo(
    () => ({
      status: status || undefined,
      company: company || undefined,
      min_score: minScore || undefined,
    }),
    [status, company, minScore],
  );

  const limit = pageSize;
  const offset = (page - 1) * limit;

  const { data, isLoading, error } = useQuery({
    queryKey: ["jobs", status, company, minScore, limit, offset],
    queryFn: () => api.jobs({ ...filters, limit, offset }),
  });

  const scoring = useQuery({
    queryKey: ["scoring-status"],
    queryFn: api.scoringStatus,
    refetchInterval: (query) => (query.state.data?.running ? 2000 : 10000),
  });

  const counts = useQuery({
    queryKey: ["jobs-count", status, company, minScore],
    queryFn: () => api.jobCount(filters),
    refetchInterval: (query) => (scoring.data?.running ? 2000 : 10000),
  });

  const startScoring = useMutation({
    mutationFn: api.startScoring,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["scoring-status"] });
      qc.invalidateQueries({ queryKey: ["jobs"] });
      qc.invalidateQueries({ queryKey: ["jobs-count"] });
    },
  });

  const stopScoring = useMutation({
    mutationFn: api.stopScoring,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["scoring-status"] }),
  });

  const scoreIgnored = useMutation({
    mutationFn: () => api.scoreIgnoredJobs(),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["scoring-status"] });
      qc.invalidateQueries({ queryKey: ["jobs"] });
      qc.invalidateQueries({ queryKey: ["jobs-count"] });
    },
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

      <ScoringPanel
        status={scoring.data}
        pending={counts.data?.pending_score ?? 0}
        ignored={scoring.data?.ignored ?? 0}
        onStart={() => startScoring.mutate()}
        onStop={() => stopScoring.mutate()}
        onScoreIgnored={() => scoreIgnored.mutate()}
        starting={startScoring.isPending}
        stopping={stopScoring.isPending}
        scoringIgnored={scoreIgnored.isPending}
        error={startScoring.error || stopScoring.error || scoreIgnored.error}
      />

      {data && (
        <>
          <p className="text-xs text-slate-500">
            Showing {data.length} of {counts.data?.total ?? data.length} matching jobs.
          </p>
          <div className="flex items-center justify-between gap-2 mt-2">
            <label className="text-xs text-slate-500">
              Page size
              <select
                value={pageSize}
                onChange={(e) => {
                  setPageSize(Number(e.target.value));
                  setPage(1);
                }}
                className="rounded-md border border-slate-300 px-2 py-1 text-xs ml-1"
              >
                {PAGE_SIZE_OPTIONS.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </label>
            <div className="flex gap-1">
              <Button
                size="sm"
                variant="outline"
                disabled={page === 1 || !counts.data}
                onClick={() => setPage(1)}
              >
                First
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={page === 1 || !counts.data}
                onClick={() => setPage(page - 1)}
              >
                Prev
              </Button>
              <span className="text-xs text-slate-600 font-mono">
                Page {page} of {Math.max(1, Math.ceil((counts.data?.total ?? 0) / pageSize))}
              </span>
              <Button
                size="sm"
                variant="outline"
                disabled={
                  page >= Math.max(1, Math.ceil((counts.data?.total ?? 0) / pageSize)) ||
                  !counts.data
                }
                onClick={() => setPage(page + 1)}
              >
                Next
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={
                  page >= Math.max(1, Math.ceil((counts.data?.total ?? 0) / pageSize)) ||
                  !counts.data
                }
                onClick={() => setPage(Math.max(1, Math.ceil((counts.data?.total ?? 0) / pageSize)))}
              >
                Last
              </Button>
            </div>
          </div>
          <DataTable
            columns={columns}
            data={data}
            emptyMessage="No jobs match these filters."
            initialSorting={[{ id: "score", desc: true }]}
          />
        </>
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

function ScoringPanel({
  status,
  pending,
  ignored,
  onStart,
  onStop,
  onScoreIgnored,
  starting,
  stopping,
  scoringIgnored,
  error,
}: {
  status?: ScoringStatus;
  pending: number;
  ignored: number;
  onStart: () => void;
  onStop: () => void;
  onScoreIgnored: () => void;
  starting: boolean;
  stopping: boolean;
  scoringIgnored: boolean;
  error: unknown;
}) {
  const running = status?.running ?? false;
  const reasons = Object.entries(status?.reasons ?? {});
  const progress = pending + (status?.considered ?? 0);

  return (
    <section className="rounded-lg border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0">
          <h2 className="text-sm font-semibold">Score all jobs</h2>
          <p className="mt-0.5 text-xs text-slate-500">
            Matches every pending job against your resume profiles with the LLM. Each job is
            scored once; rejected jobs are marked ignored with the reason recorded.
          </p>
        </div>
        <div className="ml-auto flex items-center gap-2">
          {running ? (
            <Button variant="danger" onClick={onStop} disabled={stopping}>
              <Square className="mr-1.5 h-4 w-4" />
              {status?.stopping ? "Stopping…" : "Stop scoring"}
            </Button>
          ) : (
            <Button onClick={onStart} disabled={starting || pending === 0}>
              {starting ? (
                <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />
              ) : (
                <Play className="mr-1.5 h-4 w-4" />
              )}
              {pending === 0 ? "Nothing to score" : "Start scoring"}
            </Button>
          )}
        </div>
      </div>

      <div className="mt-3 grid gap-3 sm:grid-cols-4">
        <Stat label="Pending" value={pending} />
        <Stat label="Ignored" value={ignored} />
        <Stat label="Scored" value={status?.scored ?? 0} />
        <Stat label="Errors" value={status?.errors ?? 0} />
      </div>

      <div className="mt-3 flex gap-2">
        <Button onClick={onStart} disabled={starting || pending === 0}>
          {starting ? (
            <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />
          ) : (
            <Play className="mr-1.5 h-4 w-4" />
          )}
          {pending === 0 ? "Nothing to score" : "Start scoring"}
        </Button>
        <Button
          onClick={onScoreIgnored}
          disabled={scoringIgnored || ignored === 0}
          variant="outline"
        >
          {scoringIgnored ? (
            <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />
          ) : (
            <AlertTriangle className="mr-1.5 h-4 w-4" />
          )}
          {ignored === 0 ? "Nothing to re-score" : "Re-score ignored"}
        </Button>
      </div>

      {running && progress > 0 && (
        <div className="mt-3">
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
            <div
              className="h-full bg-slate-900 transition-all"
              style={{
                width: `${Math.min(100, Math.round(((status?.considered ?? 0) / progress) * 100))}%`,
              }}
            />
          </div>
          <p className="mt-1 text-xs text-slate-500">
            {status?.considered ?? 0} of {progress} processed · {status?.elapsed_seconds ?? 0}s
            elapsed
          </p>
        </div>
      )}

      {reasons.length > 0 && (
        <div className="mt-3 rounded-md bg-slate-50 p-3">
          <div className="flex items-center gap-1.5 text-xs font-medium text-slate-700">
            <AlertTriangle className="h-3.5 w-3.5" />
            Why jobs were rejected
          </div>
          <ul className="mt-1.5 space-y-0.5">
            {reasons.map(([reason, count]) => (
              <li key={reason} className="text-xs text-slate-600">
                {REASON_LABELS[reason] ?? reason}: <span className="font-mono">{count}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {status?.last_error && (
        <p className="mt-2 text-xs text-red-600">Last error: {status.last_error}</p>
      )}
      {error != null && (
        <p className="mt-2 text-xs text-red-600">{(error as Error).message}</p>
      )}
    </section>
  );
}

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-md border border-slate-200 px-3 py-2">
      <p className="text-xs uppercase tracking-wide text-slate-500">{label}</p>
      <p className="mt-0.5 font-mono text-lg font-semibold">{value}</p>
    </div>
  );
}
