"use client";

import { ColumnDef } from "@tanstack/react-table";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { api, Company } from "@/lib/api";
import { Badge, statusColor } from "@/components/ui/badge";
import { DataTable } from "@/components/ui/data-table";

const PAGE_SIZE = 50;

export default function CompaniesPage() {
  const [search, setSearch] = useState("");
  const [contacted, setContacted] = useState("");
  const [page, setPage] = useState(0);

  const summary = useQuery({
    queryKey: ["companies", "summary"],
    queryFn: api.companySummary,
  });

  const companies = useQuery({
    queryKey: ["companies", search, contacted, page],
    queryFn: () =>
      api.companies({
        search: search || undefined,
        contacted: contacted || undefined,
        limit: PAGE_SIZE,
        offset: page * PAGE_SIZE,
      }),
    placeholderData: keepPreviousData,
  });

  const columns = useMemo<ColumnDef<Company, unknown>[]>(
    () => [
      {
        accessorKey: "name",
        header: "Company",
        cell: ({ row }) => (
          <div>
            <div className="font-medium">{row.original.name || "(unnamed)"}</div>
            {row.original.domain && (
              <div className="text-xs text-slate-500">{row.original.domain}</div>
            )}
          </div>
        ),
      },
      {
        id: "contacts",
        header: "Contacts",
        cell: ({ row }) => (
          <span className="font-mono text-xs">
            {row.original.contact_count} / {row.original.valid_contact_count} valid
          </span>
        ),
      },
      {
        accessorKey: "new_contact_count",
        header: "New",
        cell: ({ row }) => (
          <Badge color={row.original.new_contact_count > 0 ? "blue" : "gray"}>
            {row.original.new_contact_count}
          </Badge>
        ),
      },
      {
        accessorKey: "sent_count",
        header: "Sent",
        cell: ({ row }) => (
          <Badge color={row.original.sent_count > 0 ? "green" : "gray"}>
            {row.original.sent_count}
          </Badge>
        ),
      },
      {
        accessorKey: "replied_count",
        header: "Replied",
        cell: ({ row }) => (
          <Badge color={row.original.replied_count > 0 ? "green" : "gray"}>
            {row.original.replied_count}
          </Badge>
        ),
      },
      {
        accessorKey: "bounced_count",
        header: "Bounced",
        cell: ({ row }) => (
          <Badge color={row.original.bounced_count > 0 ? "red" : "gray"}>
            {row.original.bounced_count}
          </Badge>
        ),
      },
      {
        accessorKey: "emails_today",
        header: "Today",
        cell: ({ row }) => (
          <Badge color={row.original.emails_today > 0 ? "purple" : "gray"}>
            {row.original.emails_today}
          </Badge>
        ),
      },
      {
        accessorKey: "last_contacted_at",
        header: "Last contacted",
        cell: ({ row }) =>
          row.original.last_contacted_at ? (
            <span className="text-xs text-slate-600">
              {new Date(row.original.last_contacted_at).toLocaleDateString()}
            </span>
          ) : (
            <span className="text-xs text-slate-400">never</span>
          ),
      },
      {
        accessorKey: "shortlisted_jobs",
        header: "Jobs",
        cell: ({ row }) => (
          <span className="text-xs">
            {row.original.shortlisted_jobs} shortlisted / {row.original.job_count}
          </span>
        ),
      },
      {
        id: "state",
        header: "State",
        cell: ({ row }) => {
          const c = row.original;
          if (c.bounced_count > 0) return <Badge color="red">bounced</Badge>;
          if (c.replied_count > 0) return <Badge color="green">replied</Badge>;
          if (c.sent_count > 0) return <Badge color="purple">contacted</Badge>;
          if (c.queued_count > 0) return <Badge color="blue">queued</Badge>;
          if (c.new_contact_count > 0) return <Badge color="green">ready</Badge>;
          return <Badge color={statusColor("ignored")}>done</Badge>;
        },
      },
    ],
    [],
  );

  const total = companies.data?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <h1 className="text-xl font-semibold">Companies</h1>
          <p className="text-sm text-slate-500">
            Companies from the imported HR sheet, with campaign state per company.
          </p>
        </div>
        <div className="ml-auto flex flex-wrap items-end gap-2 text-sm">
          <label className="flex flex-col gap-1">
            <span className="text-xs text-slate-500">Search</span>
            <input
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(0);
              }}
              placeholder="company name…"
              className="rounded-md border border-slate-300 px-2 py-1"
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-xs text-slate-500">Contacted</span>
            <select
              value={contacted}
              onChange={(e) => {
                setContacted(e.target.value);
                setPage(0);
              }}
              className="rounded-md border border-slate-300 px-2 py-1"
            >
              <option value="">all</option>
              <option value="never">never</option>
              <option value="today">today</option>
              <option value="ever">ever</option>
            </select>
          </label>
        </div>
      </div>

      {summary.data && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Stat label="Companies" value={summary.data.companies_total} />
          <Stat label="Companies contacted today" value={summary.data.companies_today} />
          <Stat label="Emails today" value={summary.data.emails_today} />
          <Stat label="Contacts ready" value={summary.data.new_contacts} />
        </div>
      )}

      {companies.isLoading && <p className="text-sm text-slate-500">Loading…</p>}
      {companies.error && (
        <p className="text-sm text-red-600">{(companies.error as Error).message}</p>
      )}

      {companies.data && (
        <>
          <DataTable
            columns={columns}
            data={companies.data.items}
            emptyMessage="No companies match these filters."
          />
          <div className="flex items-center justify-between text-sm">
            <span className="text-slate-500">
              Page {page + 1} of {pageCount} · {total} companies
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setPage((p) => Math.max(0, p - 1))}
                disabled={page === 0}
                className="rounded-md border border-slate-300 px-3 py-1 disabled:opacity-40"
              >
                Previous
              </button>
              <button
                type="button"
                onClick={() => setPage((p) => Math.min(pageCount - 1, p + 1))}
                disabled={page >= pageCount - 1}
                className="rounded-md border border-slate-300 px-3 py-1 disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3">
      <div className="text-xs uppercase text-slate-500">{label}</div>
      <div className="text-xl font-semibold">{value}</div>
    </div>
  );
}
