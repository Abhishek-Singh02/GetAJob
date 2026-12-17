"use client";

import { ColumnDef } from "@tanstack/react-table";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { api, Contact } from "@/lib/api";
import { Badge, statusColor } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";

const PAGE_SIZE = 100;

export default function ContactsPage() {
  const qc = useQueryClient();
  const [status, setStatus] = useState("");
  const [validOnly, setValidOnly] = useState(false);
  const [company, setCompany] = useState("");
  const [page, setPage] = useState(0);

  const validate = useMutation({
    mutationFn: api.validateContacts,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["contacts"] });
    },
  });

  const recover = useMutation({
    mutationFn: api.recoverBounced,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["contacts"] });
    },
  });

  const { data, isLoading, error } = useQuery({
    queryKey: ["contacts", status, validOnly, company, page],
    queryFn: () =>
      api.contacts({
        status: status || undefined,
        valid: validOnly ? true : undefined,
        company: company || undefined,
        limit: PAGE_SIZE,
        offset: page * PAGE_SIZE,
      }),
    placeholderData: keepPreviousData,
  });

  const columns = useMemo<ColumnDef<Contact, unknown>[]>(
    () => [
      {
        accessorKey: "name",
        header: "Name",
        cell: ({ row }) => row.original.name || "–",
      },
      {
        accessorKey: "email",
        header: "Email",
        cell: ({ row }) => (
          <span className="font-mono text-xs">{row.original.email}</span>
        ),
      },
      {
        accessorKey: "company_name",
        header: "Company",
        cell: ({ row }) => row.original.company_name || "–",
      },
      {
        accessorKey: "is_role_address",
        header: "Role",
        cell: ({ row }) => row.original.role_title || "–",
      },
      {
        accessorKey: "email_valid",
        header: "Valid",
        cell: ({ row }) => (
          <Badge color={row.original.email_valid ? "green" : "red"}>
            {row.original.email_valid ? "yes" : "no"}
          </Badge>
        ),
      },
      {
        accessorKey: "mx_ok",
        header: "MX",
        cell: ({ row }) => (
          <Badge color={row.original.mx_ok ? "green" : "amber"}>
            {row.original.mx_ok ? "ok" : "fail"}
          </Badge>
        ),
      },
      {
        accessorKey: "validated_at",
        header: "Validated",
        cell: ({ row }) => (
          <span className="text-xs text-slate-500 font-mono">
            {row.original.validated_at ? new Date(row.original.validated_at).toLocaleString() : "–"}
          </span>
        ),
      },
      {
        accessorKey: "assigned_account",
        header: "Account",
        cell: ({ row }) => row.original.assigned_account || "–",
      },
      {
        accessorKey: "status",
        header: "Status",
        cell: ({ row }) => (
          <Badge color={statusColor(row.original.status)}>{row.original.status}</Badge>
        ),
      },
    ],
    [],
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <h1 className="text-xl font-semibold">Contacts</h1>
        <div className="ml-auto flex flex-wrap items-end gap-2 text-sm">
          <label className="flex flex-col gap-1">
            <span className="text-xs text-slate-500">Status</span>
            <select
              value={status}
              onChange={(e) => {
                setStatus(e.target.value);
                setPage(0);
              }}
              className="rounded-md border border-slate-300 px-2 py-1"
            >
              <option value="">all</option>
              <option value="new">new</option>
              <option value="queued">queued</option>
              <option value="sent">sent</option>
              <option value="replied">replied</option>
              <option value="bounced">bounced</option>
              <option value="suppressed">suppressed</option>
            </select>
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-xs text-slate-500">Company</span>
            <input
              value={company}
              onChange={(e) => {
                setCompany(e.target.value);
                setPage(0);
              }}
              placeholder="filter…"
              className="rounded-md border border-slate-300 px-2 py-1"
            />
          </label>
          <label className="flex items-center gap-2 pb-1">
            <input
              type="checkbox"
              checked={validOnly}
              onChange={(e) => {
                setValidOnly(e.target.checked);
                setPage(0);
              }}
            />
            <span className="text-sm">Valid only</span>
          </label>
          <button
            type="button"
            disabled={validate.isPending}
            onClick={() => validate.mutate({ unvalidated_only: true })}
            className="rounded-md border border-slate-300 bg-white px-3 py-1 text-sm disabled:opacity-40"
          >
            {validate.isPending ? "Validating…" : "Validate unvalidated"}
          </button>
          <button
            type="button"
            disabled={recover.isPending}
            onClick={() => recover.mutate({ limit: 50 })}
            className="rounded-md border border-slate-300 bg-white px-3 py-1 text-sm disabled:opacity-40"
          >
            {recover.isPending ? "Recovering…" : "Recover bounced emails"}
          </button>
          {recover.isSuccess && recover.data && recover.data.recovered > 0 && (
            <span className="text-xs text-green-600 font-medium">
              {recover.data.recovered} new email(s) recovered
            </span>
          )}
        </div>
      </div>

      {isLoading && <p className="text-sm text-slate-500">Loading…</p>}
      {error && <p className="text-sm text-red-600">{(error as Error).message}</p>}

      {data && (
        <>
          <DataTable
            columns={columns}
            data={data}
            emptyMessage="No contacts. Import an HR sheet from the backend to populate."
          />
          <div className="flex justify-end gap-2 text-sm">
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
              onClick={() => setPage((p) => p + 1)}
              disabled={data.length < PAGE_SIZE}
              className="rounded-md border border-slate-300 px-3 py-1 disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </>
      )}
    </div>
  );
}
