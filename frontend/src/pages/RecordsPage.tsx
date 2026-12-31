import { useQuery } from "@tanstack/react-query";
import { FileText, Search } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { useAuth } from "../lib/auth";
import { formatBps, formatDateShort, formatInrFromPaise } from "../lib/format";

export function RecordsPage() {
  const { persona } = useAuth();
  const [kind, setKind] = useState<string>("");
  const [memberId, setMemberId] = useState<string>("");
  const [q, setQ] = useState<string>("");

  const membersQ = useQuery({
    queryKey: ["members", persona?.persona_id],
    queryFn: () => api.members(),
    enabled: Boolean(persona),
  });
  const recordsQ = useQuery({
    queryKey: ["records", persona?.persona_id, kind, memberId, q],
    queryFn: () => api.records({ kind: kind || undefined, member_id: memberId || undefined, q: q || undefined }),
    enabled: Boolean(persona),
  });

  const rows = recordsQ.data?.records || [];

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-slate-900">Records</h1>
        <p className="mt-1 text-sm text-slate-600">
          Promoted, deduplicated accounts and holdings scoped to your active persona.
        </p>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-3 rounded-lg border border-slate-200 bg-white p-3.5">
        <div className="relative min-w-[200px] flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-4 w-4 text-slate-400" />
          <input
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search institution, scheme, or account…"
            aria-label="Search records"
            className="w-full rounded-md border border-slate-300 bg-white py-1.5 pl-8 pr-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-[#0f2544] focus:outline-none focus:ring-1 focus:ring-[#0f2544]"
          />
        </div>
        <select
          value={kind}
          onChange={(e) => setKind(e.target.value)}
          aria-label="Filter by asset type"
          className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-800 focus:border-[#0f2544] focus:outline-none focus:ring-1 focus:ring-[#0f2544]"
        >
          <option value="">All types</option>
          <option value="fd">Fixed Deposits</option>
          <option value="mf">Mutual Funds</option>
          <option value="bank">Bank Balances</option>
        </select>
        <select
          value={memberId}
          onChange={(e) => setMemberId(e.target.value)}
          aria-label="Filter by member"
          className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-800 focus:border-[#0f2544] focus:outline-none focus:ring-1 focus:ring-[#0f2544]"
        >
          <option value="">All visible members</option>
          {membersQ.data?.members.map((m) => (
            <option key={m.id} value={m.id}>
              {m.display_name}
            </option>
          ))}
        </select>
      </div>

      <div className="overflow-hidden rounded-lg border border-slate-200 bg-white">
        <div
          tabIndex={0}
          role="region"
          aria-label="Promoted holdings table"
          className="table-wrapper max-h-[600px]"
        >
          <table className="cs-table cs-stack text-left text-sm">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-500">
                <th scope="col" className="px-4 py-3">Type</th>
                <th scope="col" className="px-4 py-3">Member</th>
                <th scope="col" className="px-4 py-3">Institution / Scheme</th>
                <th scope="col" className="px-4 py-3">Ref</th>
                <th scope="col" className="px-4 py-3 text-right">Rate</th>
                <th scope="col" className="px-4 py-3 text-right">Amount</th>
                <th scope="col" className="px-4 py-3">As of</th>
                <th scope="col" className="px-4 py-3 text-right">Source</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {recordsQ.isLoading && (
                <tr>
                  <td colSpan={8} className="px-4 py-10 text-center text-slate-500">
                    Loading records…
                  </td>
                </tr>
              )}
              {!recordsQ.isLoading && rows.length === 0 && (
                <tr>
                  <td colSpan={8} className="px-4 py-10 text-center text-slate-500">
                    No promoted records match these filters. Upload and promote documents first.
                  </td>
                </tr>
              )}
              {rows.map((r, i) => (
                <tr key={`${r.account_id}-${r.scheme_name || i}`} className="hover:bg-slate-50/70">
                  <th scope="row" className="px-4 py-3 font-medium uppercase text-slate-700">
                    {r.kind}
                  </th>
                  <td data-label="Member" className="px-4 py-3 text-slate-800">
                    {r.member_name || r.member_id}
                  </td>
                  <td data-label="Institution" className="px-4 py-3 text-slate-900">
                    <div className="font-medium">{r.institution}</div>
                    {r.scheme_name && (
                      <div className="text-xs text-slate-500">{r.scheme_name}</div>
                    )}
                  </td>
                  <td data-label="Ref" className="px-4 py-3 font-mono text-xs text-slate-600">
                    {r.masked_number}
                  </td>
                  <td data-label="Rate" className="px-4 py-3 text-right tabular-nums text-slate-700">
                    {formatBps(r.rate_bps)}
                  </td>
                  <td
                    data-label="Amount"
                    className="px-4 py-3 text-right font-semibold tabular-nums text-[#0f2544]"
                  >
                    {formatInrFromPaise(r.amount_paise)}
                  </td>
                  <td data-label="As of" className="px-4 py-3 tabular-nums text-xs text-slate-500">
                    {formatDateShort(r.as_of_date)}
                  </td>
                  <td data-label="Source" className="px-4 py-3 text-right">
                    {r.source_document_id ? (
                      <Link
                        to={`/app/documents?doc=${encodeURIComponent(r.source_document_id)}`}
                        className="inline-flex items-center gap-1 text-xs font-medium text-[#0f2544] hover:underline"
                      >
                        <FileText className="h-3.5 w-3.5" />
                        View
                      </Link>
                    ) : (
                      <span className="text-xs text-slate-400">—</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
