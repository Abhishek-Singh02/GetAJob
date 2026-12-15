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
};

export type QueueBuildResult = { created: QueueItem[]; skipped: Record<string, number> };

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

export const api = {
  jobs: (params?: Record<string, string | number | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params || {}).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    const q = qs.toString();
    return request<Job[]>(`/jobs${q ? `?${q}` : ""}`);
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

  companies: (params?: Record<string, string | number | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params || {}).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    const q = qs.toString();
    return request<CompanyList>(`/companies${q ? `?${q}` : ""}`);
  },
  companySummary: () => request<CompanySummary>("/companies/summary"),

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
};
