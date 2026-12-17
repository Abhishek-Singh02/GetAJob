export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE || "http://127.0.0.1:8000";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`${res.status} ${res.statusText}: ${text}`);
  }
  return res.json() as Promise<T>;
}

export type Job = {
  id: number;
  source: string | null;
  job_url: string | null;
  title: string | null;
  company_name: string | null;
  location: string | null;
  is_remote: boolean;
  description: string | null;
  score: number | null;
  score_reason: string | null;
  matched_keywords: string[] | null;
  role_family: string | null;
  resume_choice: string | null;
  status: string;
};

export type Contact = {
  id: number;
  company_id: number | null;
  company_name: string | null;
  name: string | null;
  email: string;
  role_title: string | null;
  email_valid: boolean;
  mx_ok: boolean;
  is_role_address: boolean;
  validated_at: string | null;
  source: string | null;
  assigned_account: string | null;
  status: string;
};

export type Company = {
  id: number;
  name: string | null;
  normalized_name: string | null;
  domain: string | null;
  notes: string | null;
  contact_count: number;
  valid_contact_count: number;
  queued_count: number;
  sent_count: number;
  replied_count: number;
  bounced_count: number;
  new_contact_count: number;
  contacted_today: number;
  emails_today: number;
  last_contacted_at: string | null;
  job_count: number;
  shortlisted_jobs: number;
};

export type CompanyList = { total: number; items: Company[] };

export type CompanySummary = {
  companies_total: number;
  contacts_total: number;
  valid_contacts: number;
  new_contacts: number;
  companies_touched: number;
  companies_today: number;
  emails_today: number;
  sent_today: number;
};

export type ActionItem = {
  id: string;
  severity: "critical" | "warning" | "info";
  title: string;
  detail: string;
  cta: string;
  href: string;
};

export type FunnelStage = { stage: string; value: number };

export type TrendPoint = {
  date: string;
  sent: number;
  queued: number;
  replied: number;
  bounced: number;
};

export type OverviewAccount = {
  label: string;
  role: string | null;
  address: string;
  paused: boolean;
  paused_reason: string | null;
  sent_total: number;
  cap_today: number;
  sent_today: number;
  remaining_today: number;
};

export type Overview = {
  generated_at: string;
  mode: "live" | "dry_run";
  dry_run: boolean;
  send_window: {
    window: string;
    days: string[];
    within_window: boolean;
    timezone: string;
  };
  jobs: {
    total: number;
    by_status: Record<string, number>;
    awaiting_score: number;
    shortlisted: number;
    shortlisted_without_contact: number;
    avg_score: number | null;
    profiles_missing: string[];
  };
  contacts: { total: number; valid: number; new: number; invalid: number };
  companies: {
    total: number;
    touched: number;
    untouched: number;
    today: number;
    coverage_pct: number;
  };
  emails: {
    total: number;
    sent: number;
    sent_today: number;
    today: number;
    replied: number;
    replied_today: number;
    bounced: number;
    failed: number;
    queued: number;
    reply_rate: number | null;
    bounce_rate: number | null;
  };
  suppressions: number;
  trend: TrendPoint[];
  funnel: { jobs: FunnelStage[]; contacts: FunnelStage[] };
  accounts: OverviewAccount[];
  campaign: {
    enabled: boolean;
    companies_per_day: number;
    contacts_per_company_per_day: number;
    allowlist_size: number;
    allowlist_restricted: boolean;
  };
  action_items: ActionItem[];
  recent_activity: {
    id: number;
    subject: string;
    status: string;
    kind: string;
    account_label: string;
    contact_name: string | null;
    company_name: string | null;
    sent_at: string | null;
    error: string | null;
  }[];
};

export type Template = {
  id: number;
  name: string;
  role_family: string | null;
  kind: string;
  subject: string;
  body_text: string;
  body_html: string | null;
  active: boolean;
};

export type Account = {
  id: number;
  label: string;
  address: string;
  role: string | null;
  sent_total: number;
  paused: boolean;
  paused_reason: string | null;
  daily_cap_override: number | null;
};

export type TemplatePreview = { subject: string; body: string };

export type QueueItem = {
  email_id: number;
  account: string;
  contact_id: number;
  contact_email: string;
  contact_name: string | null;
  company: string | null;
  job_id: number | null;
  job_title: string | null;
  kind: string;
  subject: string;
  body: string;
  scheduled_for: string | null;
};

export type QueueAccountSummary = {
  account: string;
  paused: boolean;
  daily_cap: number;
  remaining_cap: number;
  queued: number;
  considered: number;
  companies: number;
  jobs: number;
  reasons: Record<string, number>;
};

export type QueueSummary = {
  date: string;
  allowlist_enabled: boolean;
  allowlist_size: number;
  shortlisted_jobs: number;
  linked_shortlisted_jobs: number;
  linked_jobs: number;
  accounts: Record<string, QueueAccountSummary>;
  notes: string[];
  next_send_at: string | null;
};

export type QueueBuildResult = {
  created: QueueItem[];
  skipped: Record<string, number>;
  summary: QueueSummary;
};

export type EmailRecord = {
  id: number;
  contact_id: number;
  job_id: number | null;
  account_label: string;
  subject: string;
  body: string;
  status: string;
  kind: string;
  error: string | null;
  sent_at: string | null;
};

export type Run = {
  id: number;
  status: string;
  sent_count: number;
  failed_count: number;
  pause_reason: string | null;
  started_at: string | null;
  ended_at: string | null;
};

export type SettingsPayload = { config: Record<string, unknown> };

export type ScrapeRun = {
  id: number;
  status: string;
  trigger: string;
  started_at: string | null;
  ended_at: string | null;
  inserted: number;
  found: number;
  sources_ok: number;
  sources_failed: number;
  duration_seconds: number | null;
  detail: Record<string, unknown> | null;
  error: string | null;
};

export type ScrapeSource = {
  id: number;
  kind: string;
  provider: string;
  name: string;
  url: string | null;
  company_id: number | null;
  enabled: boolean;
  status: string | null;
  last_run_at: string | null;
  last_status: string | null;
  last_error: string | null;
  last_inserted: number;
  total_inserted: number;
  jobs_found: number;
  notes: string | null;
};

export type ScrapeStatus = {
  running: boolean;
  active_run_id: number | null;
  last_run: ScrapeRun | null;
  sources: { total: number; enabled: number; by_kind: Record<string, number> };
  jobs: { total: number; new: number; today: number };
  runs: { total: number; failed: number };
};

export type ScoreResponse = {
  considered?: number;
  scored?: number;
  ignored?: number;
  errors?: number;
  reasons?: Record<string, number>;
  [key: string]: unknown;
};

export type ScoringStatus = {
  running: boolean;
  stopping: boolean;
  considered: number;
  scored: number;
  ignored: number;
  errors: number;
  reasons: Record<string, number>;
  pending: number;
  elapsed_seconds: number;
  last_error: string | null;
};

export type JobCount = { total: number; pending_score: number };

export const api = {
  jobs: (params?: Record<string, string | number | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params || {}).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    const q = qs.toString();
    return request<Job[]>(`/jobs${q ? `?${q}` : ""}`);
  },
  jobCount: (params?: Record<string, string | number | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params || {}).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    const q = qs.toString();
    return request<JobCount>(`/jobs/count${q ? `?${q}` : ""}`);
  },
  updateJob: (id: number, patch: Partial<Pick<Job, "status" | "resume_choice" | "role_family">>) =>
    request<Job>(`/jobs/${id}`, { method: "PATCH", body: JSON.stringify(patch) }),

  contacts: (params?: Record<string, string | number | boolean | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params || {}).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    const q = qs.toString();
    return request<Contact[]>(`/contacts${q ? `?${q}` : ""}`);
  },

  validateContacts: (params?: { unvalidated_only?: boolean; limit?: number }) => {
    const qs = new URLSearchParams();
    if (params?.unvalidated_only !== undefined) qs.set("unvalidated_only", "true");
    if (params?.limit !== undefined) qs.set("limit", String(params.limit));
    const q = qs.toString();
    return request<{ validated: number; invalid: number; total: number }>(
      `/contacts/validate${q ? `?${q}` : ""}`,
      { method: "POST" },
    );
  },

  recoverBounced: (params?: { company?: string; limit?: number }) => {
    const qs = new URLSearchParams();
    if (params?.company) qs.set("company", params.company);
    if (params?.limit !== undefined) qs.set("limit", String(params.limit));
    const q = qs.toString();
    return request<{ recovered: number; processed: number; details: unknown[] }>(
      `/contacts/recover-bounced${q ? `?${q}` : ""}`,
      { method: "POST" },
    );
  },

  companies: (params?: Record<string, string | number | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params || {}).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    const q = qs.toString();
    return request<CompanyList>(`/companies${q ? `?${q}` : ""}`);
  },
  companySummary: () => request<CompanySummary>("/companies/summary"),
  overview: () => request<Overview>("/overview"),

  templates: () => request<Template[]>("/templates"),
  templateVariables: () => request<string[]>("/templates/variables"),
  updateTemplate: (id: number, patch: Partial<Template>) =>
    request<Template>(`/templates/${id}`, { method: "PATCH", body: JSON.stringify(patch) }),
  previewTemplate: (id: number, body: { job_id?: number; contact_id?: number; subject?: string; body_text?: string }) =>
    request<TemplatePreview>(`/templates/${id}/preview`, { method: "POST", body: JSON.stringify(body) }),

  accounts: () => request<Account[]>("/accounts"),
  updateAccount: (label: string, patch: Partial<Pick<Account, "paused" | "paused_reason" | "daily_cap_override">>) =>
    request<Account>(`/accounts/${label}`, { method: "PATCH", body: JSON.stringify(patch) }),

  buildQueue: () => request<QueueBuildResult>("/queue/build", { method: "POST" }),
  emails: (params?: Record<string, string | number | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params || {}).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    const q = qs.toString();
    return request<EmailRecord[]>(`/emails${q ? `?${q}` : ""}`);
  },
  updateEmail: (id: number, patch: { subject?: string; body?: string; skip?: boolean }) =>
    request<EmailRecord>(`/emails/${id}`, { method: "PATCH", body: JSON.stringify(patch) }),

  startRun: () => request<Run>("/runs/start", { method: "POST" }),
  stopRun: () => request<Run>("/runs/stop", { method: "POST" }),
  currentRun: () => request<Run>("/runs/current"),

  settings: () => request<SettingsPayload>("/settings"),
  updateSetting: (key: string, value: unknown) =>
    request<SettingsPayload>("/settings", { method: "PATCH", body: JSON.stringify({ key, value }) }),

  pollTracker: () => request<Record<string, unknown>>("/tracker/poll", { method: "POST" }),
  enqueueFollowups: () => request<{ created: number }>("/tracker/followups", { method: "POST" }),

  scrapeStatus: () => request<ScrapeStatus>("/scrape/status"),
  scrapeRuns: (limit = 20) => request<ScrapeRun[]>(`/scrape/runs?limit=${limit}`),
  scrapeSources: () => request<ScrapeSource[]>("/scrape/sources"),
  triggerScrape: (opts?: { portals?: boolean; sources?: boolean; max_sources?: number }) => {
    const qs = new URLSearchParams();
    if (opts?.portals !== undefined) qs.set("portals", String(opts.portals));
    if (opts?.sources !== undefined) qs.set("sources", String(opts.sources));
    if (opts?.max_sources) qs.set("max_sources", String(opts.max_sources));
    const q = qs.toString();
    return request<ScrapeRun>(`/scrape/run${q ? `?${q}` : ""}`, { method: "POST" });
  },
  updateScrapeSource: (id: number, patch: Partial<Pick<ScrapeSource, "enabled" | "url" | "name" | "notes">>) =>
    request<{ id: number; enabled: boolean; name: string; url: string | null }>(
      `/scrape/sources/${id}`,
      { method: "PATCH", body: JSON.stringify(patch) },
    ),
  deleteScrapeSource: (id: number) =>
    request<{ deleted: number }>(`/scrape/sources/${id}`, { method: "DELETE" }),
  refreshScrapeSources: (limit = 25) =>
    request<{ added: number; refreshed: number; scanned: number; errors: Record<string, string> }>(
      `/scrape/sources/refresh?limit=${limit}`,
      { method: "POST" },
    ),
  importScrapeSources: (sources: { name: string; url: string; kind?: string; provider?: string }[]) =>
    request<{ added: number; skipped: number }>("/scrape/sources/import", {
      method: "POST",
      body: JSON.stringify({ sources }),
    }),
  buildProfiles: (force = false) =>
    request<Record<string, unknown>>(`/jobs/profiles/build?force=${force}`, { method: "POST" }),
  scoreJobs: (limit = 20) =>
    request<ScoreResponse>(`/jobs/score?limit=${limit}`, { method: "POST" }),
  scoreIgnoredJobs: (limit = 20) =>
    request<ScoreResponse>(`/jobs/score/ignored?limit=${limit}`, { method: "POST" }),
  scoringStatus: () => request<ScoringStatus>("/jobs/score/status"),
  startScoring: () => request<ScoringStatus>("/jobs/score/start", { method: "POST" }),
  stopScoring: () => request<ScoringStatus>("/jobs/score/stop", { method: "POST" }),
};
