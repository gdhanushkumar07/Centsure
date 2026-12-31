import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw, Save } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../lib/auth";

export function SettingsPage() {
  const { persona, personas, switchPersona } = useAuth();
  const queryClient = useQueryClient();

  const healthQ = useQuery({ queryKey: ["health"], queryFn: () => api.health() });
  const membersQ = useQuery({
    queryKey: ["members", persona?.persona_id],
    queryFn: () => api.members(),
    enabled: Boolean(persona),
  });

  const [selectedMemberId, setSelectedMemberId] = useState("");
  const [regime, setRegime] = useState<"new" | "old" | "">("");
  const [salaryRupees, setSalaryRupees] = useState("");
  const [pensionRupees, setPensionRupees] = useState("");
  const [otherIntRupees, setOtherIntRupees] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    const first = membersQ.data?.members[0]?.id || "";
    if (!selectedMemberId && first) setSelectedMemberId(first);
  }, [membersQ.data, selectedMemberId]);

  const profileQ = useQuery({
    queryKey: ["tax-profile", selectedMemberId],
    queryFn: () => api.getTaxProfile(selectedMemberId, "2026-27"),
    enabled: Boolean(selectedMemberId),
  });

  useEffect(() => {
    const p = profileQ.data?.profile;
    setRegime(p?.regime || "");
    setSalaryRupees(p?.salary_gross_paise != null ? String(p.salary_gross_paise / 100) : "");
    setPensionRupees(p?.pension_gross_paise != null ? String(p.pension_gross_paise / 100) : "");
    setOtherIntRupees(p?.other_interest_paise != null ? String(p.other_interest_paise / 100) : "");
  }, [profileQ.data]);

  const saveProfile = useMutation({
    mutationFn: () =>
      api.putTaxProfile(selectedMemberId, {
        tax_year: "2026-27",
        regime: regime === "" ? null : regime,
        salary_gross_paise: salaryRupees ? Math.round(Number(salaryRupees) * 100) : null,
        pension_gross_paise: pensionRupees ? Math.round(Number(pensionRupees) * 100) : null,
        other_interest_paise: otherIntRupees ? Math.round(Number(otherIntRupees) * 100) : null,
        deductions_paise: null,
        has_special_rate_income: false,
      }),
    onSuccess: () => {
      setNotice("Saved user-stated tax profile for TY 2026-27.");
      void queryClient.invalidateQueries({ queryKey: ["tax-profile", selectedMemberId] });
    },
    onError: (err) => setNotice((err as Error).message),
  });

  const resetDemo = useMutation({
    mutationFn: () => api.resetDemo(),
    onSuccess: () => {
      setNotice("Demo family data reset to clean seed state.");
      void queryClient.invalidateQueries();
    },
    onError: (err) => setNotice((err as Error).message),
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-slate-900">Settings</h1>
        <p className="mt-1 text-sm text-slate-600">
          Switch demo personas, inspect system readiness, or edit user-stated member tax profiles.
        </p>
      </div>

      {notice && (
        <div className="rounded-lg border border-slate-200 bg-white px-4 py-2.5 text-sm text-slate-800">
          {notice}
        </div>
      )}

      {/* System health */}
      <section className="rounded-lg border border-slate-200 bg-white p-5">
        <h2 className="text-sm font-semibold text-slate-900">System Health</h2>
        {healthQ.data ? (
          <dl className="mt-4 grid gap-4 sm:grid-cols-3 text-sm">
            <div className="rounded-md border border-slate-100 bg-slate-50 p-3">
              <dt className="text-xs text-slate-500">Database</dt>
              <dd className="mt-1.5 flex items-center gap-2 font-medium text-slate-900">
                <StatusBadge status={healthQ.data.db.status === "ok" ? "ready" : "error"} />
                <span className="text-xs text-slate-600">SQLite</span>
              </dd>
            </div>
            <div className="rounded-md border border-slate-100 bg-slate-50 p-3">
              <dt className="text-xs text-slate-500">Tax Rules ({healthQ.data.rules.tax_year || "2026-27"})</dt>
              <dd className="mt-1.5 flex items-center gap-2 font-medium text-slate-900">
                <StatusBadge status={healthQ.data.rules.verified ? "VERIFIED" : "warning"} />
                <span className="text-xs tabular-nums text-slate-600">
                  {healthQ.data.rules.verified_rules ?? 0}/{healthQ.data.rules.total_rules ?? 0} verified
                </span>
              </dd>
            </div>
            <div className="rounded-md border border-slate-100 bg-slate-50 p-3">
              <dt className="text-xs text-slate-500">LLM Provider</dt>
              <dd className="mt-1.5 text-xs text-slate-800">
                <span className="font-semibold">{healthQ.data.llm.provider}</span> ·{" "}
                <span className="font-mono">{healthQ.data.llm.model}</span>
                <div className="mt-1 text-slate-500">
                  Key: {healthQ.data.llm.api_key_configured ? "configured" : "missing"} · Streaming: off
                </div>
              </dd>
            </div>
          </dl>
        ) : (
          <p className="mt-2 text-sm text-slate-500">Checking backend health…</p>
        )}
      </section>

      {/* Demo personas */}
      <section className="rounded-lg border border-slate-200 bg-white p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">Demo Personas</h2>
            <p className="mt-0.5 text-xs text-slate-500">
              Switch between family head, member, and the isolated Iyer family fixture.
            </p>
          </div>
          {persona?.role === "head" && (
            <button
              type="button"
              onClick={() => resetDemo.mutate()}
              disabled={resetDemo.isPending}
              className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Reset family data
            </button>
          )}
        </div>
        <div className="mt-4 grid gap-3 sm:grid-cols-2">
          {personas.map((p) => {
            const active = p.persona_id === persona?.persona_id;
            return (
              <button
                key={p.persona_id}
                type="button"
                onClick={() => void switchPersona(p.persona_id)}
                className={`flex items-center justify-between rounded-lg border px-4 py-3 text-left transition-colors ${
                  active
                    ? "border-[#0f2544] bg-[#eef2f7]"
                    : "border-slate-200 bg-white hover:bg-slate-50"
                }`}
              >
                <div>
                  <p className="text-sm font-semibold text-slate-900">{p.display_name}</p>
                  <p className="text-xs text-slate-500">
                    {p.family_id} · {p.role}
                  </p>
                </div>
                {active && <StatusBadge status="ready" />}
              </button>
            );
          })}
        </div>
      </section>

      {/* Member tax profile */}
      <section className="rounded-lg border border-slate-200 bg-white p-5">
        <h2 className="text-sm font-semibold text-slate-900">Member Tax Profile (TY 2026-27)</h2>
        <p className="mt-0.5 text-xs text-slate-500">
          Updates saved here are marked <span className="font-mono">user_stated</span>, so answers
          using them carry the <span className="font-medium">Estimate</span> badge.
        </p>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            saveProfile.mutate();
          }}
          className="mt-4 grid gap-4 sm:grid-cols-2"
        >
          <div>
            <label htmlFor="tp-member" className="block text-xs font-medium text-slate-700">
              Member
            </label>
            <select
              id="tp-member"
              value={selectedMemberId}
              onChange={(e) => setSelectedMemberId(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
            >
              {membersQ.data?.members.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.display_name} ({m.relation})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="tp-regime" className="block text-xs font-medium text-slate-700">
              Tax regime
            </label>
            <select
              id="tp-regime"
              value={regime}
              onChange={(e) => setRegime(e.target.value as "new" | "old" | "")}
              className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
            >
              <option value="">Not stated</option>
              <option value="new">New regime</option>
              <option value="old">Old regime</option>
            </select>
          </div>
          <div>
            <label htmlFor="tp-salary" className="block text-xs font-medium text-slate-700">
              Gross salary (INR)
            </label>
            <input
              id="tp-salary"
              type="number"
              min="0"
              value={salaryRupees}
              onChange={(e) => setSalaryRupees(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm tabular-nums"
            />
          </div>
          <div>
            <label htmlFor="tp-pension" className="block text-xs font-medium text-slate-700">
              Gross pension (INR)
            </label>
            <input
              id="tp-pension"
              type="number"
              min="0"
              value={pensionRupees}
              onChange={(e) => setPensionRupees(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm tabular-nums"
            />
          </div>
          <div>
            <label htmlFor="tp-int" className="block text-xs font-medium text-slate-700">
              Other interest income (INR)
            </label>
            <input
              id="tp-int"
              type="number"
              min="0"
              value={otherIntRupees}
              onChange={(e) => setOtherIntRupees(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm tabular-nums"
            />
          </div>
          <div className="flex items-end">
            <button
              type="submit"
              disabled={!selectedMemberId || saveProfile.isPending}
              className="inline-flex items-center gap-1.5 rounded-md bg-[#0f2544] px-4 py-1.5 text-sm font-medium text-white hover:bg-[#1b3b6b] disabled:opacity-50"
            >
              <Save className="h-4 w-4" />
              Save profile
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
