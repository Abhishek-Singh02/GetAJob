"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, Job } from "@/lib/api";
import { Badge, statusColor } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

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
        <div className="overflow-hidden rounded-lg border border-slate-200 bg-white">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs uppercase text-slate-500">
              <tr>
                <th className="px-3 py-2">Score</th>
                <th className="px-3 py-2">Title</th>
                <th className="px-3 py-2">Company</th>
                <th className="px-3 py-2">Source</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2">Actions</th>
              </tr>
            </thead>
            <tbody>
              {data.map((job) => (
                <tr key={job.id} className="border-t border-slate-100 hover:bg-slate-50">
                  <td className="px-3 py-2 font-mono">{job.score ?? "–"}</td>
                  <td className="px-3 py-2">
                    <button className="text-left hover:underline" onClick={() => setSelected(job)}>
                      {job.title || "(untitled)"}
                    </button>
                  </td>
                  <td className="px-3 py-2">{job.company_name || "–"}</td>
                  <td className="px-3 py-2">{job.source || "–"}</td>
                  <td className="px-3 py-2">
                    <Badge color={statusColor(job.status)}>{job.status}</Badge>
                  </td>
                  <td className="px-3 py-2">
                    <div className="flex gap-1">
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={update.isPending}
                        onClick={() => update.mutate({ id: job.id, patch: { status: "shortlisted" } })}
                      >
                        Shortlist
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={update.isPending}
                        onClick={() => update.mutate({ id: job.id, patch: { status: "ignored" } })}
                      >
                        Ignore
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
              {data.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-3 py-6 text-center text-slate-500">
                    No jobs match these filters.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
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
