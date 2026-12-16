"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Briefcase,
  Building2,
  CheckCircle2,
  Clock,
  Flame,
  Globe,
  Mail,
  MailCheck,
  Send,
  ShieldAlert,
  Sparkles,
  Target,
  TrendingUp,
  Users,
} from "lucide-react";
import Link from "next/link";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api, FunnelStage, Overview, TrendPoint } from "@/lib/api";
import { Badge, statusColor } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

export default function DashboardPage() {
  const { data, isLoading, error } = useQuery({
    queryKey: ["overview"],
    queryFn: api.overview,
    refetchInterval: 15000,
  });

  if (isLoading) {
    return (
      <div className="space-y-4">
        <h1 className="text-xl font-semibold">Dashboard</h1>
        <p className="text-sm text-slate-500">Loading your campaign…</p>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="space-y-4">
        <h1 className="text-xl font-semibold">Dashboard</h1>
        <p className="text-sm text-red-600">
          {(error as Error)?.message || "Could not load the dashboard."}
        </p>
        <Button variant="outline" onClick={() => window.location.reload()}>
          Retry
        </Button>
      </div>
    );
  }

  return <Dashboard data={data} />;
}

function Dashboard({ data }: { data: Overview }) {
  const critical = data.action_items.filter((a) => a.severity === "critical");
  const warnings = data.action_items.filter((a) => a.severity === "warning");
  const infos = data.action_items.filter((a) => a.severity === "info");
  const hasActivity = data.emails.total > 0;

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start gap-3">
        <div>
          <h1 className="text-xl font-semibold">Dashboard</h1>
          <p className="text-sm text-slate-500">
            {data.emails.sent_today} sent today · {data.companies.today} companies touched ·{" "}
            {data.emails.queued} queued
          </p>
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <ModePill dryRun={data.dry_run} />
          <WindowPill within={data.send_window.within_window} window={data.send_window.window} />
          <Link href="/today">
            <Button>
              <Send className="mr-1.5 h-4 w-4" />
              Go to Today
            </Button>
          </Link>
        </div>
      </header>

      {critical.length > 0 && <ActionList items={critical} />}

      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Kpi
          icon={<Send className="h-4 w-4" />}
          label="Sent today"
          value={data.emails.sent_today}
          hint={`${data.emails.sent} all time`}
          href="/log"
        />
        <Kpi
          icon={<Target className="h-4 w-4" />}
          label="Companies covered"
          value={`${data.companies.coverage_pct}%`}
          hint={`${data.companies.touched} of ${data.companies.total} touched`}
          href="/companies"
          progress={data.companies.coverage_pct}
        />
        <Kpi
          icon={<TrendingUp className="h-4 w-4" />}
          label="Reply rate"
          value={data.emails.reply_rate === null ? "–" : `${Math.round(data.emails.reply_rate * 100)}%`}
          hint={
            data.emails.replied
              ? `${data.emails.replied} replies · ${data.emails.bounced} bounced`
              : "no sends yet"
          }
          href="/log"
        />
        <Kpi
          icon={<Briefcase className="h-4 w-4" />}
          label="Shortlisted jobs"
          value={data.jobs.shortlisted}
          hint={
            data.jobs.awaiting_score
              ? `${data.jobs.awaiting_score} waiting to score`
              : `avg score ${data.jobs.avg_score ? Math.round(data.jobs.avg_score) : "–"}`
          }
          href="/jobs"
        />
      </section>

      {warnings.length > 0 && <ActionList items={warnings} />}

      <section className="grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2 rounded-lg border border-slate-200 bg-white p-4">
          <ChartHeader
            title="Outreach pace"
            subtitle="Emails created per day, last 14 days"
            icon={<Activity className="h-4 w-4" />}
          />
          {hasActivity ? (
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={data.trend} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
                  <defs>
                    <linearGradient id="sentFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#0f172a" stopOpacity={0.25} />
                      <stop offset="100%" stopColor="#0f172a" stopOpacity={0.02} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                  <XAxis
                    dataKey="date"
                    tick={{ fontSize: 11, fill: "#64748b" }}
                    tickFormatter={(v: string) => v.slice(5)}
                    interval="preserveStartEnd"
                  />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#64748b" }} />
                  <Tooltip content={<TrendTooltip />} />
                  <Area
                    type="monotone"
                    dataKey="sent"
                    name="Sent"
                    stroke="#0f172a"
                    strokeWidth={2}
                    fill="url(#sentFill)"
                  />
                  <Area
                    type="monotone"
                    dataKey="queued"
                    name="Queued"
                    stroke="#94a3b8"
                    strokeWidth={1.5}
                    strokeDasharray="4 3"
                    fill="transparent"
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <EmptyChart
              message="No emails created yet. Build today's queue to start the pace chart."
              cta="Build queue"
              href="/today"
            />
          )}
        </div>

        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <ChartHeader
            title="Today's capacity"
            subtitle="Sends left against the daily ramp cap"
            icon={<Clock className="h-4 w-4" />}
          />
          <div className="space-y-4">
            {data.accounts.map((account) => (
              <div key={account.label}>
                <div className="flex items-baseline justify-between text-sm">
                  <span className="font-medium">
                    Account {account.label}
                    <span className="ml-2 text-xs text-slate-500">{account.role}</span>
                  </span>
                  <span className="font-mono text-xs text-slate-600">
                    {account.sent_today}/{account.cap_today}
                  </span>
                </div>
                <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-slate-100">
                  <div
                    className={`h-full rounded-full ${
                      account.paused ? "bg-red-500" : "bg-slate-900"
                    }`}
                    style={{
                      width: `${
                        account.cap_today > 0
                          ? Math.min(100, (account.sent_today / account.cap_today) * 100)
                          : 0
                      }%`,
                    }}
                  />
                </div>
                {account.paused && (
                  <p className="mt-1 text-xs text-red-600">{account.paused_reason}</p>
                )}
              </div>
            ))}
          </div>

          <div className="mt-5 rounded-md bg-slate-50 p-3 text-xs text-slate-600">
            <div className="flex items-center gap-1.5 font-medium text-slate-700">
              <ShieldAlert className="h-3.5 w-3.5" />
              Guardrails
            </div>
            <ul className="mt-1.5 space-y-1">
              <li>
                {data.campaign.enabled
                  ? `Sheet campaign on: ${data.campaign.companies_per_day} companies/day, ${data.campaign.contacts_per_company_per_day} contact/company`
                  : "Sheet campaign off: account B follows the ramp cap only"}
              </li>
              <li>
                {data.campaign.allowlist_restricted
                  ? `Allowlist active (${data.campaign.allowlist_size} address${
                      data.campaign.allowlist_size === 1 ? "" : "es"
                    })`
                  : "Allowlist empty: every valid contact is reachable"}
              </li>
              <li>
                {data.dry_run
                  ? "DRY_RUN: emails are written to data/outbox, not sent"
                  : "Live sending enabled"}
              </li>
            </ul>
          </div>
        </div>
      </section>

      <section className="grid gap-4 lg:grid-cols-2">
        <FunnelCard
          title="Job pipeline"
          subtitle="From scraped posting to application"
          stages={data.funnel.jobs}
          href="/jobs"
          cta="Open Jobs"
        />
        <FunnelCard
          title="Company outreach"
          subtitle="From imported sheet to a reply"
          stages={data.funnel.contacts}
          href="/companies"
          cta="Open Companies"
        />
      </section>

      <section className="grid gap-4 lg:grid-cols-3">
        <div className="rounded-lg border border-slate-200 bg-white p-4 lg:col-span-2">
          <ChartHeader
            title="Recent activity"
            subtitle="Latest emails across both accounts"
            icon={<Mail className="h-4 w-4" />}
          />
          {data.recent_activity.length === 0 ? (
            <p className="py-6 text-center text-sm text-slate-500">
              Nothing sent yet. The Log page will list every email once the queue runs.
            </p>
          ) : (
            <ul className="divide-y divide-slate-100">
              {data.recent_activity.map((item) => (
                <li key={item.id} className="flex items-start gap-3 py-2.5">
                  <Badge color={statusColor(item.status)}>{item.status}</Badge>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium">{item.subject}</p>
                    <p className="truncate text-xs text-slate-500">
                      {item.company_name || "–"}
                      {item.contact_name ? ` · ${item.contact_name}` : ""} · account{" "}
                      {item.account_label}
                    </p>
                    {item.error && <p className="truncate text-xs text-red-600">{item.error}</p>}
                  </div>
                  <span className="shrink-0 text-xs text-slate-400">
                    {item.sent_at ? new Date(item.sent_at).toLocaleDateString() : "–"}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="space-y-4">
          <div className="rounded-lg border border-slate-200 bg-white p-4">
            <ChartHeader
              title="Quick actions"
              subtitle="Shortcuts to the things you do daily"
              icon={<Sparkles className="h-4 w-4" />}
            />
            <div className="space-y-2">
              <QuickAction
                href="/scraper"
                icon={<Globe className="h-4 w-4" />}
                label="Scrape new jobs"
                detail={`${data.jobs.total} jobs in the pipeline`}
              />
              <QuickAction
                href="/today"
                icon={<Send className="h-4 w-4" />}
                label="Build and start today's queue"
                detail={`${data.emails.queued} already queued`}
              />
              <QuickAction
                href="/jobs"
                icon={<Briefcase className="h-4 w-4" />}
                label="Review shortlisted jobs"
                detail={`${data.jobs.shortlisted} shortlisted`}
              />
              <QuickAction
                href="/companies"
                icon={<Building2 className="h-4 w-4" />}
                label="Find untouched companies"
                detail={`${data.companies.untouched} never contacted`}
              />
              <QuickAction
                href="/contacts"
                icon={<Users className="h-4 w-4" />}
                label="Check contact quality"
                detail={`${data.contacts.invalid} invalid · ${data.contacts.new} fresh`}
              />
              <QuickAction
                href="/log"
                icon={<MailCheck className="h-4 w-4" />}
                label="Poll the inbox for replies"
                detail={`${data.emails.replied} replies so far`}
              />
            </div>
          </div>

          {infos.length > 0 && <ActionList items={infos} title="Notes" />}
        </div>
      </section>
    </div>
  );
}

function Kpi({
  icon,
  label,
  value,
  hint,
  href,
  progress,
}: {
  icon: React.ReactNode;
  label: string;
  value: string | number;
  hint: string;
  href: string;
  progress?: number;
}) {
  return (
    <Link href={href} className="group rounded-lg border border-slate-200 bg-white p-4 transition hover:border-slate-400">
      <div className="flex items-center gap-2 text-xs uppercase tracking-wide text-slate-500">
        <span className="text-slate-400">{icon}</span>
        {label}
      </div>
      <div className="mt-2 flex items-baseline gap-2">
        <span className="text-2xl font-semibold">{value}</span>
        <ArrowRight className="h-3.5 w-3.5 text-slate-300 transition group-hover:translate-x-0.5 group-hover:text-slate-500" />
      </div>
      <p className="mt-0.5 text-xs text-slate-500">{hint}</p>
      {progress !== undefined && (
        <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-slate-100">
          <div
            className="h-full rounded-full bg-slate-900"
            style={{ width: `${Math.min(100, progress)}%` }}
          />
        </div>
      )}
    </Link>
  );
}

function ActionList({
  items,
  title = "Needs attention",
}: {
  items: Overview["action_items"];
  title?: string;
}) {
  if (items.length === 0) return null;
  const icons = {
    critical: <AlertTriangle className="h-4 w-4 text-red-600" />,
    warning: <Flame className="h-4 w-4 text-amber-600" />,
    info: <CheckCircle2 className="h-4 w-4 text-slate-400" />,
  };
  const borders = {
    critical: "border-red-200 bg-red-50",
    warning: "border-amber-200 bg-amber-50",
    info: "border-slate-200 bg-white",
  };

  return (
    <section className="space-y-2">
      <h2 className="text-sm font-medium text-slate-600">{title}</h2>
      <div className="grid gap-2">
        {items.map((item) => (
          <div
            key={item.id}
            className={`flex flex-wrap items-center gap-3 rounded-lg border p-3 ${borders[item.severity]}`}
          >
            <span className="shrink-0">{icons[item.severity]}</span>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium">{item.title}</p>
              <p className="text-xs text-slate-600">{item.detail}</p>
            </div>
            <Link href={item.href}>
              <Button size="sm" variant={item.severity === "critical" ? "default" : "outline"}>
                {item.cta}
                <ArrowRight className="ml-1.5 h-3.5 w-3.5" />
              </Button>
            </Link>
          </div>
        ))}
      </div>
    </section>
  );
}

function FunnelCard({
  title,
  subtitle,
  stages,
  href,
  cta,
}: {
  title: string;
  subtitle: string;
  stages: FunnelStage[];
  href: string;
  cta: string;
}) {
  const max = Math.max(...stages.map((s) => s.value), 1);
  const colors = ["#0f172a", "#334155", "#64748b", "#94a3b8", "#cbd5e1", "#e2e8f0"];

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4">
      <ChartHeader title={title} subtitle={subtitle} icon={<Target className="h-4 w-4" />} />
      <div className="h-56">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={stages} layout="vertical" margin={{ top: 0, right: 16, left: 8, bottom: 0 }}>
            <XAxis type="number" hide allowDecimals={false} />
            <YAxis
              type="category"
              dataKey="stage"
              width={112}
              tick={{ fontSize: 11, fill: "#475569" }}
            />
            <Tooltip content={<FunnelTooltip />} cursor={{ fill: "#f1f5f9" }} />
            <Bar dataKey="value" radius={[0, 4, 4, 0]} barSize={22}>
              {stages.map((_, index) => (
                <Cell key={index} fill={colors[index % colors.length]} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <Link
        href={href}
        className="mt-2 inline-flex items-center text-sm font-medium text-slate-700 hover:underline"
      >
        {cta}
        <ArrowRight className="ml-1 h-3.5 w-3.5" />
      </Link>
    </div>
  );
}

function QuickAction({
  href,
  icon,
  label,
  detail,
}: {
  href: string;
  icon: React.ReactNode;
  label: string;
  detail: string;
}) {
  return (
    <Link
      href={href}
      className="flex items-center gap-3 rounded-md border border-slate-200 px-3 py-2 transition hover:border-slate-400 hover:bg-slate-50"
    >
      <span className="text-slate-400">{icon}</span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-medium">{label}</span>
        <span className="block truncate text-xs text-slate-500">{detail}</span>
      </span>
      <ArrowRight className="h-3.5 w-3.5 shrink-0 text-slate-300" />
    </Link>
  );
}

function ChartHeader({
  title,
  subtitle,
  icon,
}: {
  title: string;
  subtitle: string;
  icon: React.ReactNode;
}) {
  return (
    <div className="mb-3 flex items-start gap-2">
      <span className="mt-0.5 text-slate-400">{icon}</span>
      <div>
        <h2 className="text-sm font-semibold">{title}</h2>
        <p className="text-xs text-slate-500">{subtitle}</p>
      </div>
    </div>
  );
}

function EmptyChart({
  message,
  cta,
  href,
}: {
  message: string;
  cta: string;
  href: string;
}) {
  return (
    <div className="flex h-64 flex-col items-center justify-center gap-3 rounded-md border border-dashed border-slate-300 text-center">
      <p className="max-w-xs text-sm text-slate-500">{message}</p>
      <Link href={href}>
        <Button size="sm" variant="outline">
          {cta}
          <ArrowRight className="ml-1.5 h-3.5 w-3.5" />
        </Button>
      </Link>
    </div>
  );
}

function ModePill({ dryRun }: { dryRun: boolean }) {
  return dryRun ? (
    <Badge color="amber">DRY RUN</Badge>
  ) : (
    <Badge color="green">LIVE SENDING</Badge>
  );
}

function WindowPill({ within, window }: { within: boolean; window: string }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium ${
        within ? "bg-green-100 text-green-700" : "bg-slate-100 text-slate-600"
      }`}
    >
      <Clock className="h-3 w-3" />
      {within ? `Sending now (${window})` : `Outside window (${window})`}
    </span>
  );
}

function TrendTooltip({ active, payload, label }: any) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-md border border-slate-200 bg-white px-3 py-2 text-xs shadow-sm">
      <p className="font-medium">{label}</p>
      {payload.map((entry: any) => (
        <p key={entry.dataKey} className="text-slate-600">
          {entry.name}: {entry.value}
        </p>
      ))}
    </div>
  );
}

function FunnelTooltip({ active, payload }: any) {
  if (!active || !payload?.length) return null;
  const entry = payload[0];
  return (
    <div className="rounded-md border border-slate-200 bg-white px-3 py-2 text-xs shadow-sm">
      <p className="font-medium">{entry.payload.stage}</p>
      <p className="text-slate-600">{entry.value}</p>
    </div>
  );
}
