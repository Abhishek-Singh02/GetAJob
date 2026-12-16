"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Building2,
  CheckCircle2,
  Globe,
  Loader2,
  Play,
  RefreshCw,
  Search,
  Sparkles,
  Timer,
  Trash2,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { api, ScrapeRun, ScrapeSource } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

export default function ScraperPage() {
  const qc = useQueryClient();
  const [message, setMessage] = useState<string | null>(null);

  const status = useQuery({
    queryKey: ["scrape-status"],
    queryFn: api.scrapeStatus,
    refetchInterval: 5000,
  });

  const runs = useQuery({
    queryKey: ["scrape-runs"],
    queryFn: () => api.scrapeRuns(15),
    refetchInterval: 5000,
  });

  const sources = useQuery({
    queryKey: ["scrape-sources"],
    queryFn: api.scrapeSources,
  });

  const scrape = useMutation({
    mutationFn: (opts?: { portals?: boolean; sources?: boolean }) => api.triggerScrape(opts),
    onSuccess: (run: ScrapeRun) => {
      setMessage(`Scrape #${run.id} started.`);
      qc.invalidateQueries({ queryKey: ["scrape-status"] });
      qc.invalidateQueries({ queryKey: ["scrape-runs"] });
    },
    onError: (error: Error) => setMessage(error.message),
  });

  const refreshSources = useMutation({
    mutationFn: () => api.refreshScrapeSources(25),
    onSuccess: (result) => {
      setMessage(`Discovered ${result.added} new source(s), refreshed ${result.refreshed}.`);
      qc.invalidateQueries({ queryKey: ["scrape-sources"] });
      qc.invalidateQueries({ queryKey: ["scrape-status"] });
    },
    onError: (error: Error) => setMessage(error.message),
  });

  const toggleSource = useMutation({
    mutationFn: ({ id, enabled }: { id: number; enabled: boolean }) =>
      api.updateScrapeSource(id, { enabled }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["scrape-sources"] }),
    onError: (error: Error) => setMessage(error.message),
  });

  const deleteSource = useMutation({
    mutationFn: (id: number) => api.deleteScrapeSource(id),
    onSuccess: () => {
      setMessage("Source removed.");
      qc.invalidateQueries({ queryKey: ["scrape-sources"] });
      qc.invalidateQueries({ queryKey: ["scrape-status"] });
    },
    onError: (error: Error) => setMessage(error.message),
  });

  const buildProfiles = useMutation({
    mutationFn: () => api.buildProfiles(false),
    onSuccess: () => setMessage("Resume profiles built."),
    onError: (error: Error) => setMessage(error.message),
  });

  const scoreJobs = useMutation({
    mutationFn: () => api.scoreJobs(20),
    onSuccess: (result) => {
      const reasons = Object.entries(result.reasons ?? {})
        .map(([reason, count]) => `${reason}: ${count}`)
        .join(", ");
      setMessage(
        `Scored ${result.scored ?? 0} job(s), rejected ${result.ignored ?? 0}` +
          (reasons ? ` (${reasons})` : "") +
          `.`,
      );
      qc.invalidateQueries({ queryKey: ["scrape-status"] });
    },
    onError: (error: Error) => setMessage(error.message),
  });

  const busy = scrape.isPending || refreshSources.isPending;

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start gap-3">
        <div>
          <h1 className="text-xl font-semibold">Scraper</h1>
          <p className="text-sm text-slate-500">
            Pull new jobs from job portals, ATS boards and company career pages.
          </p>
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            onClick={() => qc.invalidateQueries({ queryKey: ["scrape-status"] })}
          >
            <RefreshCw className="mr-1.5 h-4 w-4" />
            Refresh
          </Button>
          <Button
            onClick={() => scrape.mutate({ portals: true, sources: true })}
            disabled={busy || status.data?.running}
          >
            {status.data?.running ? (
              <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />
            ) : (
              <Play className="mr-1.5 h-4 w-4" />
            )}
            {status.data?.running ? "Scrape running" : "Scrape now"}
          </Button>
        </div>
      </header>

      {message && (
        <div className="rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-700">
          {message}
        </div>
      )}

      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat
          icon={<Timer className="h-4 w-4" />}
          label="Last run"
          value={
            status.data?.last_run
              ? status.data.last_run.status
              : "never"
          }
          hint={
            status.data?.last_run
              ? `${status.data.last_run.inserted} new · ${formatWhen(
                  status.data.last_run.ended_at || status.data.last_run.started_at,
                )}`
              : "No scrape has run yet"
          }
        />
        <Stat
          icon={<Globe className="h-4 w-4" />}
          label="Sources"
          value={`${status.data?.sources.enabled ?? 0}/${status.data?.sources.total ?? 0}`}
          hint={`enabled of ${status.data?.sources.total ?? 0} known boards`}
        />
        <Stat
          icon={<Search className="h-4 w-4" />}
          label="Jobs scraped"
          value={status.data?.jobs.total ?? 0}
          hint={`${status.data?.jobs.new ?? 0} new · ${status.data?.jobs.today ?? 0} today`}
        />
        <Stat
          icon={<CheckCircle2 className="h-4 w-4" />}
          label="Failed runs"
          value={status.data?.runs.failed ?? 0}
          hint={`${status.data?.runs.total ?? 0} total runs`}
        />
      </section>

      <section className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <h2 className="text-sm font-semibold">Scrape actions</h2>
          <p className="mt-0.5 text-xs text-slate-500">
            Portals use your search profiles. Company sources are ATS and career pages.
          </p>
          <div className="mt-3 grid gap-2 sm:grid-cols-2">
            <ActionButton
              label="Scrape everything"
              detail="Portals + all enabled company sources"
              icon={<Play className="h-4 w-4" />}
              onClick={() => scrape.mutate({ portals: true, sources: true })}
              disabled={busy || status.data?.running}
            />
            <ActionButton
              label="Scrape portals only"
              detail="Indeed / Naukri style job boards"
              icon={<Globe className="h-4 w-4" />}
              onClick={() => scrape.mutate({ portals: true, sources: false })}
              disabled={busy || status.data?.running}
            />
            <ActionButton
              label="Scrape company sources"
              detail="Greenhouse, Lever, Ashby, Workday, career pages"
              icon={<Building2 className="h-4 w-4" />}
              onClick={() => scrape.mutate({ portals: false, sources: true })}
              disabled={busy || status.data?.running}
            />
            <ActionButton
              label="Discover new sources"
              detail="Probe company domains for ATS boards"
              icon={<Search className="h-4 w-4" />}
              onClick={() => refreshSources.mutate()}
              disabled={busy}
            />
          </div>
        </div>

        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <h2 className="text-sm font-semibold">Match and score</h2>
          <p className="mt-0.5 text-xs text-slate-500">
            Build your resume profiles, then score the freshly scraped jobs.
          </p>
          <div className="mt-3 grid gap-2 sm:grid-cols-2">
            <ActionButton
              label="Build profiles"
              detail="Extract skills and role families from your resumes"
              icon={<Sparkles className="h-4 w-4" />}
              onClick={() => buildProfiles.mutate()}
              disabled={buildProfiles.isPending}
            />
            <ActionButton
              label="Score new jobs"
              detail="Score up to 20 pending jobs against your profiles"
              icon={<CheckCircle2 className="h-4 w-4" />}
              onClick={() => scoreJobs.mutate()}
              disabled={scoreJobs.isPending}
            />
            <div className="rounded-md border border-slate-200 px-3 py-2 text-sm">
              <span className="block font-medium">Score all jobs</span>
              <span className="block text-xs text-slate-500">
                Start or stop a background run over every pending job
              </span>
              <Link
                href="/jobs"
                className="mt-1.5 inline-block text-xs font-medium text-blue-600 hover:underline"
              >
                Open the jobs page →
              </Link>
            </div>
          </div>
          <div className="mt-3 rounded-md bg-slate-50 p-3 text-xs text-slate-600">
            <div className="flex items-center gap-1.5 font-medium text-slate-700">
              <AlertTriangle className="h-3.5 w-3.5" />
              Daily loop
            </div>
            <ul className="mt-1.5 space-y-1">
              <li>1. Scrape now (portals + company sources)</li>
              <li>2. Build profiles once, then score new jobs</li>
              <li>
                3. Review{" "}
                <Link href="/jobs" className="underline">
                  shortlisted jobs
                </Link>
              </li>
            </ul>
          </div>
        </div>
      </section>

      <section className="rounded-lg border border-slate-200 bg-white p-4">
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <h2 className="text-sm font-semibold">Company sources</h2>
          <Badge color="blue">{sources.data?.length ?? 0} registered</Badge>
          <span className="text-xs text-slate-500">
            Disable a board to skip it on the next run.
          </span>
        </div>
        {sources.isLoading ? (
          <p className="py-6 text-center text-sm text-slate-500">Loading sources…</p>
        ) : !sources.data || sources.data.length === 0 ? (
          <div className="flex flex-col items-center gap-3 rounded-md border border-dashed border-slate-300 py-8 text-center">
            <p className="max-w-md text-sm text-slate-500">
              No ATS or career-page sources yet. Click "Discover new sources" to probe your
              imported companies.
            </p>
            <Button size="sm" variant="outline" onClick={() => refreshSources.mutate()} disabled={busy}>
              <Search className="mr-1.5 h-4 w-4" />
              Discover sources
            </Button>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-left text-xs uppercase tracking-wide text-slate-500">
                  <th className="py-2 pr-3">Source</th>
                  <th className="py-2 pr-3">Kind</th>
                  <th className="py-2 pr-3">Last status</th>
                  <th className="py-2 pr-3 text-right">Found</th>
                  <th className="py-2 pr-3 text-right">Inserted</th>
                  <th className="py-2 pr-3 text-right">Total</th>
                  <th className="py-2 text-right">Enabled</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {sources.data.map((source: ScrapeSource) => (
                  <tr key={source.id}>
                    <td className="py-2 pr-3">
                      <p className="font-medium">{source.name}</p>
                      {source.url && (
                        <a
                          href={source.url}
                          target="_blank"
                          rel="noreferrer"
                          className="truncate text-xs text-slate-500 hover:underline"
                        >
                          {source.url}
                        </a>
                      )}
                      {source.last_error && (
                        <p className="text-xs text-red-600">{source.last_error}</p>
                      )}
                    </td>
                    <td className="py-2 pr-3">
                      <Badge color={source.kind === "ats" ? "purple" : "gray"}>
                        {source.provider || source.kind}
                      </Badge>
                    </td>
                    <td className="py-2 pr-3">
                      {source.last_status ? (
                        <Badge
                          color={
                            source.last_status === "ok"
                              ? "green"
                              : source.last_status === "error"
                              ? "red"
                              : "gray"
                          }
                        >
                          {source.last_status}
                        </Badge>
                      ) : (
                        <span className="text-xs text-slate-400">not run</span>
                      )}
                    </td>
                    <td className="py-2 pr-3 text-right font-mono text-xs">{source.jobs_found}</td>
                    <td className="py-2 pr-3 text-right font-mono text-xs">
                      {source.last_inserted}
                    </td>
                    <td className="py-2 pr-3 text-right font-mono text-xs">
                      {source.total_inserted}
                    </td>
                    <td className="py-2 text-right">
                      <div className="flex items-center justify-end gap-1.5">
                        <Button
                          size="sm"
                          variant={source.enabled ? "default" : "outline"}
                          onClick={() =>
                            toggleSource.mutate({ id: source.id, enabled: !source.enabled })
                          }
                          disabled={toggleSource.isPending}
                        >
                          {source.enabled ? "On" : "Off"}
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          title="Remove source"
                          onClick={() => deleteSource.mutate(source.id)}
                          disabled={deleteSource.isPending}
                        >
                          <Trash2 className="h-4 w-4 text-red-600" />
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="rounded-lg border border-slate-200 bg-white p-4">
        <h2 className="mb-3 text-sm font-semibold">Run history</h2>
        {runs.isLoading ? (
          <p className="py-6 text-center text-sm text-slate-500">Loading runs…</p>
        ) : !runs.data || runs.data.length === 0 ? (
          <p className="py-6 text-center text-sm text-slate-500">No scrapes yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-left text-xs uppercase tracking-wide text-slate-500">
                  <th className="py-2 pr-3">#</th>
                  <th className="py-2 pr-3">Started</th>
                  <th className="py-2 pr-3">Trigger</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3 text-right">Found</th>
                  <th className="py-2 pr-3 text-right">Inserted</th>
                  <th className="py-2 text-right">Duration</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {runs.data.map((run: ScrapeRun) => (
                  <tr key={run.id}>
                    <td className="py-2 pr-3 font-mono text-xs">{run.id}</td>
                    <td className="py-2 pr-3 text-xs text-slate-600">
                      {formatWhen(run.started_at)}
                    </td>
                    <td className="py-2 pr-3 text-xs text-slate-600">{run.trigger}</td>
                    <td className="py-2 pr-3">
                      <Badge
                        color={
                          run.status === "completed"
                            ? "green"
                            : run.status === "failed"
                            ? "red"
                            : "blue"
                        }
                      >
                        {run.status}
                      </Badge>
                    </td>
                    <td className="py-2 pr-3 text-right font-mono text-xs">{run.found}</td>
                    <td className="py-2 pr-3 text-right font-mono text-xs">{run.inserted}</td>
                    <td className="py-2 text-right font-mono text-xs">
                      {run.duration_seconds ? `${run.duration_seconds}s` : "–"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

function Stat({
  icon,
  label,
  value,
  hint,
}: {
  icon: React.ReactNode;
  label: string;
  value: string | number;
  hint: string;
}) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4">
      <div className="flex items-center gap-2 text-xs uppercase tracking-wide text-slate-500">
        <span className="text-slate-400">{icon}</span>
        {label}
      </div>
      <div className="mt-2 text-2xl font-semibold">{value}</div>
      <p className="mt-0.5 text-xs text-slate-500">{hint}</p>
    </div>
  );
}

function ActionButton({
  label,
  detail,
  icon,
  onClick,
  disabled,
}: {
  label: string;
  detail: string;
  icon: React.ReactNode;
  onClick: () => void;
  disabled?: boolean;
}) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className="flex items-start gap-3 rounded-md border border-slate-200 px-3 py-2 text-left transition hover:border-slate-400 hover:bg-slate-50 disabled:pointer-events-none disabled:opacity-50"
    >
      <span className="mt-0.5 text-slate-400">{icon}</span>
      <span className="min-w-0">
        <span className="block text-sm font-medium">{label}</span>
        <span className="block text-xs text-slate-500">{detail}</span>
      </span>
    </button>
  );
}

function formatWhen(value: string | null): string {
  if (!value) return "–";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}
