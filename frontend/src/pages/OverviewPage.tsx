import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowRight, FileUp, ShieldCheck } from "lucide-react";
import { Link } from "react-router-dom";
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";
import { api } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../lib/auth";

const SLICE_COLORS: Record<string, string> = {
  "Fixed Deposits": "#10372e",
  "Mutual Funds": "#b86b2b",
  Bank: "#244f75",
};

export function OverviewPage() {
  const { persona } = useAuth();
  const overview = useQuery({
    queryKey: ["overview", persona?.persona_id],
    queryFn: () => api.overview(),
    enabled: Boolean(persona),
  });
  const health = useQuery({
    queryKey: ["health"],
    queryFn: () => api.health(),
  });

  if (!persona || overview.isLoading || !overview.data) {
    return <p className="text-sm text-slate-500">Loading portfolio overview…</p>;
  }
  if (overview.isError) {
    return (
      <div className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
        {(overview.error as Error).message}
      </div>
    );
  }

  const data = overview.data;
  const chartData = data.totals_by_kind
    ? [
        { name: "Fixed Deposits", value: data.totals_by_kind.fd.paise, pct: data.allocation.fd },
        { name: "Mutual Funds", value: data.totals_by_kind.mf.paise, pct: data.allocation.mf },
        { name: "Bank", value: data.totals_by_kind.bank.paise, pct: data.allocation.bank },
      ].filter((d) => d.value > 0)
    : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-slate-900">Overview</h1>
          <p className="mt-1 text-sm text-slate-600">{data.scope_note}</p>
        </div>
        <div className="flex items-center gap-2">
          <Link
            to="/app/documents"
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            <FileUp className="h-4 w-4" />
            Upload PDFs
          </Link>
          <Link
            to="/app/copilot"
            className="inline-flex items-center gap-1.5 rounded-md bg-[#0f2544] px-3 py-1.5 text-sm font-medium text-white hover:bg-[#1b3b6b]"
          >
            Ask Copilot
            <ArrowRight className="h-4 w-4" />
          </Link>
        </div>
      </div>

      {/* Rules verification honesty notice */}
      {health.data && !health.data.rules.verified && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-200 bg-amber-50/70 px-4 py-3 text-sm text-amber-900">
          <div className="flex items-center gap-2.5">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>
              Tax rules file ({health.data.rules.tax_year || "2026-27"}) is unverified (
              {health.data.rules.verified_rules ?? 0}/{health.data.rules.total_rules ?? 0} verified).
              Tax calculations remain locked until owner verification.
            </span>
          </div>
          <Link to="/app/settings" className="text-xs font-semibold underline hover:text-amber-950">
            Inspect status
          </Link>
        </div>
      )}

      {data.holding_count === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-300 bg-white px-6 py-14 text-center">
          <ShieldCheck className="mx-auto h-9 w-9 text-slate-400" />
          <h2 className="mt-3 text-base font-semibold text-slate-900">
            No promoted holdings in this scope yet
          </h2>
          <p className="mx-auto mt-1 max-w-md text-sm text-slate-600">
            Upload your synthetic FD receipts, bank statements, and mutual fund holdings in
            Documents, review any flagged fields, and promote them to populate totals.
          </p>
          <Link
            to="/app/documents"
            className="mt-5 inline-flex items-center gap-2 rounded-md bg-[#0f2544] px-4 py-2 text-sm font-medium text-white hover:bg-[#1b3b6b]"
          >
            <FileUp className="h-4 w-4" />
            Go to Documents
          </Link>
        </div>
      ) : (
        <>
          {/* Solid Editorial Summary strip */}
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-xl bg-[#0d2b24] p-5 text-white">
              <p className="text-xs font-medium uppercase tracking-wide text-[#c7d3ce]">
                Tracked Assets
              </p>
              <p className="mt-2 text-2xl font-semibold tabular-nums">{data.total.display}</p>
              <p className="mt-1 text-xs text-[#e0a263]">
                {data.holding_count} promoted record(s)
              </p>
            </div>
            <div className="rounded-xl border border-[#e6e3dc] border-t-4 border-t-[#10372e] bg-white p-5">
              <p className="text-xs font-semibold uppercase tracking-wide text-[#10372e]">
                Fixed Deposits
              </p>
              <p className="mt-2 text-xl font-semibold tabular-nums text-[#141817]">
                {data.totals_by_kind?.fd.display || "₹0"}
              </p>
              <p className="mt-1 text-xs font-medium tabular-nums text-[#6b7370]">
                {data.allocation.fd}%
              </p>
            </div>
            <div className="rounded-xl border border-[#e6e3dc] border-t-4 border-t-[#b86b2b] bg-white p-5">
              <p className="text-xs font-semibold uppercase tracking-wide text-[#8f501b]">
                Mutual Funds
              </p>
              <p className="mt-2 text-xl font-semibold tabular-nums text-[#141817]">
                {data.totals_by_kind?.mf.display || "₹0"}
              </p>
              <p className="mt-1 text-xs font-medium tabular-nums text-[#6b7370]">
                {data.allocation.mf}%
              </p>
            </div>
            <div className="rounded-xl border border-[#e6e3dc] border-t-4 border-t-[#244f75] bg-white p-5">
              <p className="text-xs font-semibold uppercase tracking-wide text-[#244f75]">
                Bank Balances
              </p>
              <p className="mt-2 text-xl font-semibold tabular-nums text-[#141817]">
                {data.totals_by_kind?.bank.display || "₹0"}
              </p>
              <p className="mt-1 text-xs font-medium tabular-nums text-[#6b7370]">
                {data.allocation.bank}%
              </p>
            </div>
          </div>

          <div className="grid gap-6 lg:grid-cols-[1.2fr_1fr]">
            {/* Allocation chart */}
            <section className="rounded-lg border border-slate-200 bg-white p-5">
              <h2 className="text-sm font-semibold text-slate-900">Asset Allocation</h2>
              <p className="mt-0.5 text-xs text-slate-500">
                Largest-remainder rounding sums to exactly 100.00%.
              </p>
              <div className="mt-4 grid items-center gap-6 sm:grid-cols-[200px_1fr]">
                <div className="h-48 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={chartData}
                        dataKey="value"
                        nameKey="name"
                        innerRadius={54}
                        outerRadius={80}
                        stroke="#ffffff"
                        strokeWidth={2}
                      >
                        {chartData.map((entry) => (
                          <Cell key={entry.name} fill={SLICE_COLORS[entry.name] || "#64748b"} />
                        ))}
                      </Pie>
                      <Tooltip
                        formatter={(_v, _n, item) => [
                          `${item.payload.pct}%`,
                          item.payload.name,
                        ]}
                      />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
                <ul className="space-y-3 text-sm">
                  {chartData.map((d) => (
                    <li key={d.name} className="flex items-center justify-between gap-3">
                      <span className="flex items-center gap-2 text-slate-700">
                        <span
                          className="h-2.5 w-2.5 rounded-sm"
                          style={{ backgroundColor: SLICE_COLORS[d.name] }}
                        />
                        {d.name}
                      </span>
                      <span className="tabular-nums font-semibold text-slate-900">{d.pct}%</span>
                    </li>
                  ))}
                </ul>
              </div>
            </section>

            {/* Data quality & document status */}
            <section className="rounded-lg border border-slate-200 bg-white p-5">
              <h2 className="text-sm font-semibold text-slate-900">Data Quality</h2>
              <p className="mt-0.5 text-xs text-slate-500">
                Document pipeline status and open cross-document conflicts.
              </p>
              <div className="mt-4 divide-y divide-slate-100 text-sm">
                <div className="flex items-center justify-between py-2.5">
                  <span className="text-slate-600">Open conflicts</span>
                  {data.open_conflicts > 0 ? (
                    <Link to="/app/documents" className="inline-flex items-center gap-2">
                      <StatusBadge status="CONFLICT" />
                      <span className="tabular-nums font-semibold text-rose-700">
                        {data.open_conflicts}
                      </span>
                    </Link>
                  ) : (
                    <span className="tabular-nums font-medium text-slate-900">0</span>
                  )}
                </div>
                {Object.entries(data.document_counts).map(([status, count]) => (
                  <div key={status} className="flex items-center justify-between py-2.5">
                    <StatusBadge status={status} />
                    <span className="tabular-nums font-semibold text-slate-900">{count}</span>
                  </div>
                ))}
              </div>
              {data.calculation_trace.length > 0 && (
                <div className="mt-4 rounded-md border border-slate-100 bg-slate-50 p-3">
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                    Allocation trace
                  </p>
                  <ul className="mt-1.5 space-y-1 font-mono text-[11px] text-slate-600">
                    {data.calculation_trace.map((t, i) => (
                      <li key={i} className="flex justify-between gap-2">
                        <span>{t.label}</span>
                        <span className="tabular-nums font-medium text-slate-800">
                          {t.value || t.expression}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </section>
          </div>
        </>
      )}
    </div>
  );
}
