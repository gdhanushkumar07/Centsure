import { useQuery } from "@tanstack/react-query";
import { FlaskConical } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../lib/auth";

export function EvalLabPage() {
  const { persona } = useAuth();
  const runsQ = useQuery({
    queryKey: ["eval-runs", persona?.persona_id],
    queryFn: () => api.evalRuns(),
    enabled: Boolean(persona),
  });

  const runs = runsQ.data?.runs || [];

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-slate-900">Evaluation Lab</h1>
        <p className="mt-1 text-sm text-slate-600">
          Stored benchmark runs comparing plain LLM (B0), naive RAG (B1), and Centsure.
        </p>
      </div>

      {runsQ.isLoading && <p className="text-sm text-slate-500">Loading stored evaluation runs…</p>}

      {!runsQ.isLoading && runs.length === 0 && (
        <div className="rounded-lg border border-dashed border-slate-300 bg-white px-6 py-16 text-center">
          <FlaskConical className="mx-auto h-9 w-9 text-slate-400" />
          <h2 className="mt-3 text-base font-semibold text-slate-900">No evaluation runs yet</h2>
          <p className="mx-auto mt-1.5 max-w-md text-sm text-slate-600">
            Evaluation metrics are never fabricated or pre-filled with placeholders. Run the offline
            runner or fault-injection suite to record real measurements.
          </p>
          <div className="mx-auto mt-6 inline-block rounded-md border border-slate-200 bg-slate-50 px-4 py-2 font-mono text-xs text-slate-700">
            python -m eval.run --system centsure --split dev
          </div>
        </div>
      )}

      {runs.length > 0 && (
        <div className="overflow-hidden rounded-lg border border-slate-200 bg-white">
          <div tabIndex={0} role="region" aria-label="Stored evaluation runs" className="table-wrapper">
            <table className="cs-table cs-stack text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-500">
                  <th scope="col" className="px-4 py-3">System</th>
                  <th scope="col" className="px-4 py-3">Split</th>
                  <th scope="col" className="px-4 py-3">Rules</th>
                  <th scope="col" className="px-4 py-3">Commit</th>
                  <th scope="col" className="px-4 py-3 text-right">Cases</th>
                  <th scope="col" className="px-4 py-3 text-right">Confidently wrong</th>
                  <th scope="col" className="px-4 py-3 text-right">Correctness</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {runs.map((r) => (
                  <tr key={r.id}>
                    <th scope="row" className="px-4 py-3 font-medium text-slate-900">
                      {r.system}
                    </th>
                    <td data-label="Split" className="px-4 py-3 font-mono text-xs text-slate-600">
                      {r.split}
                    </td>
                    <td data-label="Rules" className="px-4 py-3 font-mono text-xs text-slate-600">
                      {r.rules_version || "—"}
                    </td>
                    <td data-label="Commit" className="px-4 py-3 font-mono text-xs text-slate-500">
                      {r.git_commit || "—"}
                    </td>
                    <td data-label="Cases" className="px-4 py-3 text-right tabular-nums">
                      {String(r.metrics.total_cases ?? "—")}
                    </td>
                    <td data-label="Confidently wrong" className="px-4 py-3 text-right tabular-nums font-semibold">
                      {String(r.metrics.confidently_wrong_count ?? "—")}
                    </td>
                    <td data-label="Correctness" className="px-4 py-3 text-right tabular-nums">
                      {typeof r.metrics.answer_correctness === "number"
                        ? `${(r.metrics.answer_correctness * 100).toFixed(1)}%`
                        : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
