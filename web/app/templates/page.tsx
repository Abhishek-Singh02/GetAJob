"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { api, Template } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

export default function TemplatesPage() {
  const qc = useQueryClient();
  const { data: templates } = useQuery({ queryKey: ["templates"], queryFn: api.templates });
  const { data: variables } = useQuery({ queryKey: ["template-variables"], queryFn: api.templateVariables });
  const { data: jobs } = useQuery({ queryKey: ["jobs", "for-preview"], queryFn: () => api.jobs({ limit: 100 }) });
  const { data: contacts } = useQuery({ queryKey: ["contacts", "for-preview"], queryFn: () => api.contacts({ limit: 100 }) });

  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [subject, setSubject] = useState("");
  const [bodyText, setBodyText] = useState("");
  const [jobId, setJobId] = useState<string>("");
  const [contactId, setContactId] = useState<string>("");

  const selected: Template | undefined = useMemo(
    () => templates?.find((t) => t.id === selectedId),
    [templates, selectedId],
  );

  useEffect(() => {
    if (!selectedId && templates && templates.length > 0) setSelectedId(templates[0].id);
  }, [templates, selectedId]);

  useEffect(() => {
    if (selected) {
      setSubject(selected.subject);
      setBodyText(selected.body_text);
    }
  }, [selected]);

  const save = useMutation({
    mutationFn: () => api.updateTemplate(selected!.id, { subject, body_text: bodyText }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["templates"] }),
  });

  const preview = useMutation({
    mutationFn: () =>
      api.previewTemplate(selected!.id, {
        subject,
        body_text: bodyText,
        job_id: jobId ? Number(jobId) : undefined,
        contact_id: contactId ? Number(contactId) : undefined,
      }),
  });

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Templates</h1>

      <div className="grid gap-4 md:grid-cols-[220px_1fr]">
        <aside className="space-y-1">
          {templates?.map((t) => (
            <button
              key={t.id}
              onClick={() => setSelectedId(t.id)}
              className={`w-full rounded-md px-3 py-2 text-left text-sm ${
                t.id === selectedId ? "bg-slate-900 text-white" : "hover:bg-slate-100"
              }`}
            >
              <div className="font-medium">{t.name}</div>
              <div className={`text-xs ${t.id === selectedId ? "text-slate-300" : "text-slate-500"}`}>
                {t.kind}
                {t.role_family ? ` · ${t.role_family}` : ""}
              </div>
            </button>
          ))}
          {templates && templates.length === 0 && (
            <p className="text-sm text-slate-500">No templates yet.</p>
          )}
        </aside>

        {selected && (
          <section className="space-y-3">
            <div className="flex flex-wrap gap-2">
              <Badge color="blue">{selected.kind}</Badge>
              {selected.role_family && <Badge color="purple">{selected.role_family}</Badge>}
              <Badge color={selected.active ? "green" : "gray"}>{selected.active ? "active" : "inactive"}</Badge>
            </div>

            <label className="block text-sm">
              <span className="text-xs font-medium uppercase text-slate-500">Subject</span>
              <input
                value={subject}
                onChange={(e) => setSubject(e.target.value)}
                className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2"
              />
            </label>

            <label className="block text-sm">
              <span className="text-xs font-medium uppercase text-slate-500">Body</span>
              <textarea
                value={bodyText}
                onChange={(e) => setBodyText(e.target.value)}
                rows={16}
                className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-xs"
              />
            </label>

            {variables && variables.length > 0 && (
              <details className="rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-xs">
                <summary className="cursor-pointer font-medium text-slate-600">
                  Available variables ({variables.length})
                </summary>
                <div className="mt-2 flex flex-wrap gap-1">
                  {variables.map((v) => (
                    <button
                      key={v}
                      type="button"
                      onClick={() => setBodyText((t) => `${t}{{${v}}}`)}
                      className="rounded bg-white px-1.5 py-0.5 font-mono text-[11px] text-slate-700 ring-1 ring-slate-200 hover:bg-slate-100"
                    >
                      {v}
                    </button>
                  ))}
                </div>
              </details>
            )}

            <div className="flex flex-wrap items-end gap-2 text-sm">
              <label className="flex flex-col gap-1">
                <span className="text-xs text-slate-500">Preview job</span>
                <select
                  value={jobId}
                  onChange={(e) => setJobId(e.target.value)}
                  className="rounded-md border border-slate-300 px-2 py-1"
                >
                  <option value="">none</option>
                  {jobs?.map((j) => (
                    <option key={j.id} value={j.id}>
                      {j.title} — {j.company_name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex flex-col gap-1">
                <span className="text-xs text-slate-500">Preview contact</span>
                <select
                  value={contactId}
                  onChange={(e) => setContactId(e.target.value)}
                  className="rounded-md border border-slate-300 px-2 py-1"
                >
                  <option value="">none</option>
                  {contacts?.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name || c.email}
                    </option>
                  ))}
                </select>
              </label>
              <Button variant="outline" onClick={() => preview.mutate()} disabled={preview.isPending}>
                Preview
              </Button>
              <Button onClick={() => save.mutate()} disabled={save.isPending}>
                {save.isPending ? "Saving…" : "Save"}
              </Button>
            </div>

            {save.isSuccess && <p className="text-sm text-green-600">Saved.</p>}
            {save.error && <p className="text-sm text-red-600">{(save.error as Error).message}</p>}

            {preview.data && (
              <div className="rounded-lg border border-slate-200 bg-white p-4">
                <p className="text-xs font-medium uppercase text-slate-500">Rendered subject</p>
                <p className="mb-3 font-medium">{preview.data.subject}</p>
                <p className="text-xs font-medium uppercase text-slate-500">Rendered body</p>
                <p className="whitespace-pre-wrap text-sm">{preview.data.body}</p>
              </div>
            )}
            {preview.error && <p className="text-sm text-red-600">{(preview.error as Error).message}</p>}
          </section>
        )}
      </div>
    </div>
  );
}
