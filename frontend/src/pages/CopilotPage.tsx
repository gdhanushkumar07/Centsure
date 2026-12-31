import { useMutation, useQuery } from "@tanstack/react-query";
import { AlertCircle, ChevronDown, Send, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import type { AnswerPayload } from "../api/client";
import { ReceiptDrawer } from "../components/ReceiptDrawer";
import { StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../lib/auth";

const SUGGESTED_QUESTIONS = [
  "What are our total tracked assets?",
  "Which institution has our largest FD?",
  "Show FD vs mutual fund allocation",
  "How much tax will I save if I move my ₹5 lakh FD?",
  "What is the net benefit of breaking the FD?",
  "What is the TDS on Priya's FD?",
  "What is our term insurance cover?",
];

interface ChatTurn {
  id: string;
  question: string;
  answer: AnswerPayload;
}

export function CopilotPage() {
  const { persona } = useAuth();
  const navigate = useNavigate();

  const [sessionId, setSessionId] = useState<string | null>(null);
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [input, setInput] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [activeCitationId, setActiveCitationId] = useState<string | null>(null);
  const [clarifyInputs, setClarifyInputs] = useState<Record<string, Record<string, string>>>({});

  const membersQ = useQuery({
    queryKey: ["members", persona?.persona_id],
    queryFn: () => api.members(),
    enabled: Boolean(persona),
  });

  const askMut = useMutation({
    mutationFn: async ({ text, supplied }: { text: string; supplied?: Record<string, unknown> }) => {
      let sid = sessionId;
      if (!sid) {
        const sess = await api.createChatSession();
        sid = sess.session_id;
        setSessionId(sid);
      }
      const answer = await api.askMessage(sid, text, supplied || {});
      return { question: text, answer };
    },
    onSuccess: ({ question, answer }) => {
      setErrorMsg(null);
      setTurns((prev) => [...prev, { id: answer.message_id || String(Date.now()), question, answer }]);
      setInput("");
    },
    onError: (err) => setErrorMsg((err as Error).message),
  });

  const submitQuestion = (q: string) => {
    const trimmed = q.trim();
    if (!trimmed) return;
    askMut.mutate({ text: trimmed });
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-slate-900">Copilot</h1>
        <p className="mt-1 text-sm text-slate-600">
          Every number is computed deterministically and linked to an immutable receipt. No
          unverified text is streamed.
        </p>
      </div>

      {/* Starter questions */}
      <div className="flex flex-wrap gap-2">
        {SUGGESTED_QUESTIONS.map((q) => (
          <button
            key={q}
            type="button"
            disabled={askMut.isPending}
            onClick={() => submitQuestion(q)}
            className="rounded-full border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:border-[#0f2544] hover:text-[#0f2544] disabled:opacity-50"
          >
            {q}
          </button>
        ))}
      </div>

      {errorMsg && (
        <div className="flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* Conversation turns */}
      <div className="space-y-6">
        {turns.length === 0 && (
          <div className="rounded-lg border border-dashed border-slate-300 bg-white px-6 py-12 text-center">
            <ShieldCheck className="mx-auto h-8 w-8 text-slate-400" />
            <p className="mt-2 text-sm font-medium text-slate-800">
              Ask a question or pick a suggested prompt above.
            </p>
            <p className="mt-1 text-xs text-slate-500">
              Answers display status, calculation table, clickable evidence citations, assumptions,
              and honest gaps.
            </p>
          </div>
        )}

        {turns.map((turn) => {
          const ans = turn.answer;
          const citeMap = new Map(ans.citations.map((c) => [c.marker, c]));
          const formValues = clarifyInputs[turn.id] || {};
          const setVal = (key: string, val: string) =>
            setClarifyInputs((prev) => ({
              ...prev,
              [turn.id]: { ...(prev[turn.id] || {}), [key]: val },
            }));

          return (
            <article key={turn.id} className="space-y-3">
              <div className="ml-auto max-w-2xl rounded-lg bg-[#0f2544] px-4 py-2.5 text-sm text-white">
                {turn.question}
              </div>

              <div className="overflow-hidden rounded-lg border border-slate-200 bg-white shadow-xs">
                {/* 1. Status header */}
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 bg-slate-50/70 px-5 py-3">
                  <div className="flex items-center gap-2.5">
                    <StatusBadge status={ans.status} />
                    <span className="font-mono text-[11px] text-slate-500">{ans.intent}</span>
                  </div>
                  {ans.degraded && (
                    <span className="text-xs font-medium text-amber-800">
                      Template fallback (LLM unavailable or draft rejected)
                    </span>
                  )}
                </div>

                {/* 2. Direct headline & explanation */}
                <div className="space-y-2 px-5 py-4">
                  <h2 className="text-base font-semibold text-slate-900">{ans.headline}</h2>
                  <p className="text-sm leading-relaxed text-slate-700">{ans.explanation}</p>
                </div>

                {/* Clarification form for NEEDS_INPUT */}
                {ans.status === "NEEDS_INPUT" && ans.required_inputs.length > 0 && (
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      const supplied: Record<string, unknown> = { ...formValues };
                      if (supplied.held_period_rate) {
                        supplied.held_period_rate_bps = Math.round(
                          Number(supplied.held_period_rate) * 100,
                        );
                      }
                      askMut.mutate({ text: turn.question, supplied });
                    }}
                    className="mx-5 mb-4 space-y-3 rounded-lg border border-amber-200 bg-amber-50/50 p-4"
                  >
                    {ans.required_inputs.map((req) => (
                      <div key={req.key}>
                        <label
                          htmlFor={`${turn.id}-${req.key}`}
                          className="block text-xs font-semibold text-slate-900"
                        >
                          {req.label}
                        </label>
                        <p className="mt-0.5 text-xs text-slate-600">{req.why}</p>
                        {req.options && req.options.length > 0 ? (
                          <select
                            id={`${turn.id}-${req.key}`}
                            required
                            value={formValues[req.key] || ""}
                            onChange={(e) => setVal(req.key, e.target.value)}
                            className="mt-1.5 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
                          >
                            <option value="">Choose an option…</option>
                            {req.options.map((opt) => (
                              <option key={opt} value={opt}>
                                {opt.replaceAll("_", " ")}
                              </option>
                            ))}
                          </select>
                        ) : (
                          <input
                            id={`${turn.id}-${req.key}`}
                            type={req.type === "number" ? "number" : "text"}
                            step={req.type === "number" ? "0.01" : undefined}
                            required
                            value={formValues[req.key] || ""}
                            onChange={(e) => setVal(req.key, e.target.value)}
                            placeholder={req.type === "number" ? "e.g. 6.00" : ""}
                            className="mt-1.5 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
                          />
                        )}
                      </div>
                    ))}
                    {formValues.destination === "parent" && (
                      <div className="grid gap-3 sm:grid-cols-2">
                        <div>
                          <label className="block text-xs font-medium text-slate-700">
                            Recipient member
                          </label>
                          <select
                            value={formValues.destination_member_id || ""}
                            onChange={(e) => setVal("destination_member_id", e.target.value)}
                            className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
                          >
                            <option value="">Auto-detect parent</option>
                            {membersQ.data?.members.map((m) => (
                              <option key={m.id} value={m.id}>
                                {m.display_name} ({m.relation})
                              </option>
                            ))}
                          </select>
                        </div>
                        <div>
                          <label className="block text-xs font-medium text-slate-700">
                            Move date
                          </label>
                          <input
                            type="date"
                            value={formValues.move_date || "2027-01-01"}
                            onChange={(e) => setVal("move_date", e.target.value)}
                            className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
                          />
                        </div>
                      </div>
                    )}
                    <button
                      type="submit"
                      disabled={askMut.isPending}
                      className="rounded-md bg-[#0f2544] px-3.5 py-1.5 text-xs font-medium text-white hover:bg-[#1b3b6b]"
                    >
                      Calculate with these inputs
                    </button>
                  </form>
                )}

                {/* 3. Calculation table */}
                {ans.calculation.length > 0 && (
                  <div className="border-t border-slate-100 px-5 py-3">
                    <table className="w-full text-sm">
                      <tbody className="divide-y divide-slate-100">
                        {ans.calculation.map((row, idx) => (
                          <tr key={idx}>
                            <td className="py-2 text-slate-700">{row.label}</td>
                            <td className="py-2 text-right font-semibold tabular-nums text-slate-900">
                              {row.value}
                            </td>
                            <td className="py-2 pl-3 text-right">
                              <div className="inline-flex flex-wrap justify-end gap-1">
                                {row.citations.map((marker) => {
                                  const cit = citeMap.get(marker);
                                  return (
                                    <button
                                      key={marker}
                                      type="button"
                                      onClick={() => {
                                        if (cit?.citation_id) {
                                          setActiveCitationId(cit.citation_id);
                                        }
                                      }}
                                      className="rounded border border-slate-300 bg-slate-50 px-1.5 py-0.5 font-mono text-[11px] font-medium text-[#0f2544] hover:border-[#0f2544] hover:bg-[#eef2f7]"
                                    >
                                      [{marker}]
                                    </button>
                                  );
                                })}
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                {/* 4. Evidence chips */}
                {ans.citations.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5 border-t border-slate-100 bg-slate-50/40 px-5 py-2.5 text-xs">
                    <span className="font-medium text-slate-500">Evidence:</span>
                    {ans.citations.map((c) => (
                      <button
                        key={c.citation_id}
                        type="button"
                        onClick={() => setActiveCitationId(c.citation_id)}
                        className="rounded-md border border-slate-200 bg-white px-2 py-0.5 font-mono text-[11px] text-[#0f2544] hover:border-[#0f2544]"
                      >
                        [{c.marker}] {c.document || c.rule_id || c.kind}
                      </button>
                    ))}
                  </div>
                )}

                {/* 5. Assumptions & Missing Information */}
                {(ans.assumptions.length > 0 || ans.missing_information.length > 0) && (
                  <div className="grid gap-4 border-t border-slate-100 px-5 py-3 text-xs sm:grid-cols-2">
                    {ans.assumptions.length > 0 && (
                      <div>
                        <p className="font-semibold uppercase tracking-wide text-slate-500">
                          Assumptions
                        </p>
                        <ul className="mt-1 list-disc space-y-1 pl-4 text-slate-600">
                          {ans.assumptions.map((a, i) => (
                            <li key={i}>{a}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                    {ans.missing_information.length > 0 && (
                      <div>
                        <p className="font-semibold uppercase tracking-wide text-amber-800">
                          Missing / Notes
                        </p>
                        <ul className="mt-1 list-disc space-y-1 pl-4 text-amber-900">
                          {ans.missing_information.map((m, i) => (
                            <li key={i}>{m}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>
                )}

                {/* Verifier checks collapsible */}
                {ans.checks.length > 0 && (
                  <details className="border-t border-slate-100 px-5 py-2.5 text-xs">
                    <summary className="flex cursor-pointer items-center gap-1.5 font-medium text-slate-500 hover:text-slate-800">
                      <ChevronDown className="h-3.5 w-3.5" />
                      Verifier checks ({ans.checks.filter((c) => c.passed).length}/
                      {ans.checks.length} passed)
                    </summary>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {ans.checks.map((chk) => (
                        <span
                          key={chk.id}
                          className={`rounded border px-2 py-0.5 font-mono text-[11px] ${
                            chk.passed
                              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                              : "border-rose-200 bg-rose-50 text-rose-800"
                          }`}
                        >
                          {chk.id}: {chk.passed ? "pass" : "fail"}
                        </span>
                      ))}
                    </div>
                  </details>
                )}

                {/* 6. Disclaimer */}
                <div className="border-t border-slate-100 bg-slate-50 px-5 py-2 text-[11px] text-slate-500">
                  Calculations and evidence only — not financial advice.
                </div>
              </div>
            </article>
          );
        })}
      </div>

      {/* Composer */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          submitQuestion(input);
        }}
        className="sticky bottom-4 rounded-lg border border-slate-300 bg-white p-2 shadow-sm"
      >
        <div className="flex items-center gap-2">
          <input
            type="text"
            maxLength={500}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask about your holdings, FD interest, allocation, or moving an FD…"
            aria-label="Ask Centsure Copilot"
            className="flex-1 bg-transparent px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none"
          />
          <span className="hidden text-[11px] tabular-nums text-slate-400 sm:inline">
            {input.length}/500
          </span>
          <button
            type="submit"
            disabled={!input.trim() || askMut.isPending}
            className="inline-flex items-center gap-1.5 rounded-md bg-[#0f2544] px-3.5 py-2 text-sm font-medium text-white hover:bg-[#1b3b6b] disabled:opacity-50"
          >
            <Send className="h-4 w-4" />
            {askMut.isPending ? "Checking…" : "Ask"}
          </button>
        </div>
      </form>

      <ReceiptDrawer
        citationId={activeCitationId}
        onClose={() => setActiveCitationId(null)}
        onOpenDocument={(docId, page) => {
          navigate(`/app/documents?doc=${encodeURIComponent(docId)}&page=${page || 1}`);
        }}
      />
    </div>
  );
}
