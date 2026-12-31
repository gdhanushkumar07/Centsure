import {
  AlertTriangle,
  ArrowRight,
  Ban,
  Calculator,
  CheckCircle2,
  Cpu,
  Database,
  FileSearch,
  FileText,
  FlaskConical,
  GitBranch,
  Layers,
  Lock,
  LogIn,
  Scale,
  SearchCheck,
  ShieldCheck,
  Sparkles,
  Upload,
} from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../lib/auth";

const MOVE_SCENARIOS = [
  {
    id: "same_owner",
    label: "Another bank, same owner",
    badge: "ESTIMATE" as const,
    headline: "₹0 income-tax change",
    summary:
      "Ownership does not change, so taxable interest stays identical. TDS deduction across banks may shift, though TDS is not final tax.",
    citation: "move_fd:same_owner",
    bar: "bg-[#244f75]",
    tint: "bg-[#eef4f9]",
    border: "border-[#cbdbe8]",
  },
  {
    id: "spouse",
    label: "Gift to spouse / minor child",
    badge: "ESTIMATE" as const,
    headline: "No tax saving (clubbed back)",
    summary:
      "Interest is clubbed back with the transferor under Income-tax Act, 2025 s.99 (formerly s.64). Centsure cites the rule instead of guessing savings.",
    citation: "rule:clubbing · s.99",
    bar: "bg-[#b86b2b]",
    tint: "bg-[#fbf3eb]",
    border: "border-[#ebd2ba]",
  },
  {
    id: "parent",
    label: "Gift to parent / adult child",
    badge: "ESTIMATE" as const,
    headline: "₹9,230 full year · ₹2,307.50 TY 2026-27",
    summary:
      "Computed from Arjun's and Kamala's actual tax profiles using tax(base + interest) − tax(base), apportioned by move date (1 Jan 2027), plus honest TDS & held-period rate notes.",
    citation: "fd_sahyadri_arjun.pdf#p1 · s.156(2)",
    bar: "bg-[#146c43]",
    tint: "bg-[#eaf5ef]",
    border: "border-[#c2e0cf]",
  },
  {
    id: "reinvest",
    label: "Reinvest in another instrument",
    badge: "UNSUPPORTED" as const,
    headline: "Declined honestly in MVP",
    summary:
      "Reinvesting triggers capital-gains rules and unknown future returns. Centsure abstains cleanly instead of hallucinating expected returns.",
    citation: "Policy D6 · Capital gains declined",
    bar: "bg-[#9e2a2b]",
    tint: "bg-[#fbecec]",
    border: "border-[#e8c5c5]",
  },
];

const FIVE_TRAPS = [
  {
    num: "01",
    title: "Timing trap",
    body: "Moving on 1 Jan 2027 shifts only the remaining quarter of interest (₹8,875), not a full year (₹35,500).",
  },
  {
    num: "02",
    title: "Tax ≠ money saved",
    body: "Premature withdrawal earns the held-period card rate less a 1% penalty. If the card rate is missing, net benefit is flagged incomplete.",
  },
  {
    num: "03",
    title: "Slab × interest is wrong",
    body: "Near the rebate threshold, tax jumps discontinuously. Code always computes tax(base + interest) − tax(base).",
  },
  {
    num: "04",
    title: "Outdated 1961 law",
    body: "Sections 87A, 115BAC, and 64 became s.156, s.202, and s.99 under the Income-tax Act, 2025. Rules stay locked until verified.",
  },
  {
    num: "05",
    title: "Double counting",
    body: "The same FD appears in both a receipt and a portfolio summary — and conflicts (₹5,00,000 vs ₹5,50,000) never auto-resolve.",
  },
];

const PIPELINE_STEPS = [
  {
    step: "01",
    title: "Upload Guard & Extraction",
    icon: Upload,
    desc: "Validates PDF magic bytes, size, page limit, SHA-256 dedup, and public-demo allowlist. PyMuPDF extracts exact text and word bounding boxes.",
  },
  {
    step: "02",
    title: "Validation & Conflict Detection",
    icon: AlertTriangle,
    desc: "Checks 0–15% rate bounds (catches 71% typo), bank running balances, MF sums, and cross-document disagreements before staging promotes.",
  },
  {
    step: "03",
    title: "Scoped Hybrid Retrieval",
    icon: FileSearch,
    desc: "Hand-written SQL for exact figures, escaped SQLite FTS5 BM25 + fastembed ONNX NumPy cosine merged via RRF. Scope filters BEFORE ranking.",
  },
  {
    step: "04",
    title: "Pure Decimal Engine",
    icon: Calculator,
    desc: "Zero floats, zero LLM math, zero unverified rules. Computes holdings, allocation (exact 100.00%), incremental tax, TDS, and surcharge.",
  },
  {
    step: "05",
    title: "Placeholder Writer (No Digits)",
    icon: Sparkles,
    desc: "Groq receives symbolic IDs only (never numbers). It returns prose with {{c1}} placeholders and [f1] markers — never raw digits.",
  },
  {
    step: "06",
    title: "Verifier V1–V9 & Receipt",
    icon: ShieldCheck,
    desc: "Blocks digits, number words, raw sections, polarity flips, advice, and out-of-scope sources. One retry, then deterministic template fallback.",
  },
];

const VERIFIER_CHECKS = [
  { id: "V1", title: "Zero raw digits", desc: "Unicode digit scan outside placeholders and citations." },
  { id: "V2", title: "No spelled amounts", desc: "Blocks lakh, crore, percent, rupees, and number words." },
  { id: "V3", title: "Valid references", desc: "Every {{id}} and [marker] must exist in facts/citations." },
  { id: "V4", title: "No raw sections/dates", desc: "Blocks s.64, 87A, 115BAC, and month names inline." },
  { id: "V5", title: "Polarity match", desc: "“Save” vs “no saving” vs “costs more” matches result sign." },
  { id: "V6", title: "Verbatim quotes", desc: "Quoted text must appear verbatim in the cited chunk." },
  { id: "V7", title: "Scope enforcement", desc: "Every cited source must belong to the caller's scope." },
  { id: "V8", title: "No advice language", desc: "Blocks “you should invest”, “guaranteed”, “risk-free”." },
  { id: "V9", title: "Status downgrade", desc: "Conflicts or user-stated inputs never render as Verified." },
];

const TECH_STACK = [
  {
    group: "Frontend",
    icon: Layers,
    items: [
      "React 19 + TypeScript",
      "Vite 8 + Tailwind CSS v4",
      "TanStack Query",
      "Recharts + react-pdf (pdf.js)",
      "Vitest + Lucide Icons",
    ],
  },
  {
    group: "Backend & Data",
    icon: Database,
    items: [
      "Python 3.12 + FastAPI",
      "Pydantic v2 contracts",
      "SQLAlchemy 2 + Alembic",
      "SQLite + FTS5 (BM25)",
      "Pure Decimal (paise & bps)",
    ],
  },
  {
    group: "Retrieval & LLM",
    icon: Cpu,
    items: [
      "PyMuPDF (word boxes)",
      "fastembed (ONNX bge-small-en-v1.5)",
      "NumPy exact cosine + RRF",
      "Groq openai/gpt-oss-120b",
      "SHA-256 SQLite response cache",
    ],
  },
  {
    group: "Trust & Safety",
    icon: Lock,
    items: [
      "Zero unverified streaming",
      "Prompt-injection firewall",
      "Family & member tenant isolation",
      "Public-demo SHA-256 allowlist",
      "Ruff + Secret scan + GitHub CI",
    ],
  },
];

const RECEIPT_TABS = {
  field: {
    label: "Field [f1]",
    icon: FileText,
    title: "fd_sahyadri_arjun.pdf · Page 1",
    rows: [
      ["Extracted field", "principal_paise"],
      ["Printed value", "INR 5,00,000"],
      ["Annual rate", "7.10% (710 bps)"],
      ["Held-period rate", "Not specified (flagged)"],
    ],
  },
  calc: {
    label: "Calc [c1]",
    icon: Calculator,
    title: "move_fd:parent · Decimal Engine",
    rows: [
      ["Annual FD interest", "₹35,500"],
      ["Arjun added tax (25% + 4% cess)", "₹9,230"],
      ["Kamala added tax (rebate)", "₹0"],
      ["TY 2026-27 (1 Jan–31 Mar)", "₹2,307.50"],
    ],
  },
  rule: {
    label: "Rule [r1]",
    icon: Scale,
    title: "Versioned YAML · TY 2026-27",
    rows: [
      ["New regime slabs", "s.202 (IT Act, 2025)"],
      ["Rebate & marginal relief", "s.156(2)"],
      ["Clubbing rule", "s.99 (spouse/minor)"],
      ["Production gate", "Refused while verified_by=null"],
    ],
  },
} as const;

export function LandingPage() {
  const { persona } = useAuth();
  const [scenarioIdx, setScenarioIdx] = useState(2);
  const [receiptTab, setReceiptTab] = useState<keyof typeof RECEIPT_TABS>("calc");
  const scenario = MOVE_SCENARIOS[scenarioIdx];
  const receipt = RECEIPT_TABS[receiptTab];
  const ReceiptIcon = receipt.icon;

  return (
    <div className="min-h-screen bg-[#f7f6f2] text-[#141817]">
      {/* Top Navbar — Solid Deep Forest */}
      <header className="sticky top-0 z-30 border-b border-white/10 bg-[#0d2b24] text-white">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4 sm:px-6 lg:px-8">
          <Link to="/" className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-md bg-[#b86b2b] text-white">
              <ShieldCheck className="h-4.5 w-4.5" aria-hidden="true" />
            </div>
            <span className="text-base font-semibold tracking-tight text-white">Centsure</span>
          </Link>

          <nav className="hidden items-center gap-7 text-sm font-medium text-[#cbd5d1] md:flex">
            <a href="#problem" className="transition-colors hover:text-white">
              Problem
            </a>
            <a href="#how-it-works" className="transition-colors hover:text-white">
              How It Works
            </a>
            <a href="#verifier" className="transition-colors hover:text-white">
              Trust Checks
            </a>
            <a href="#evaluation" className="transition-colors hover:text-white">
              Evaluation
            </a>
            <a href="#tech-stack" className="transition-colors hover:text-white">
              Tech Stack
            </a>
          </nav>

          <div className="flex items-center gap-2.5">
            <Link
              to="/login"
              className="inline-flex items-center gap-1.5 rounded-md border border-white/20 px-3 py-1.5 text-sm font-medium text-white transition-colors hover:bg-white/10"
            >
              <LogIn className="h-4 w-4" />
              {persona ? "Switch Persona" : "Sign In"}
            </Link>
            <Link
              to={persona ? "/app" : "/login"}
              className="inline-flex items-center gap-1.5 rounded-md bg-[#d98a45] px-3.5 py-1.5 text-sm font-semibold text-[#141817] transition-colors hover:bg-[#e59a58]"
            >
              {persona ? "Open App" : "Try Demo"}
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </div>
      </header>

      {/* Hero Section — Solid Deep Forest Green */}
      <section className="relative overflow-hidden bg-[#0d2b24] text-white">
        <div className="hero-grid-bg pointer-events-none absolute inset-0" aria-hidden="true" />
        <div className="relative mx-auto grid max-w-6xl items-center gap-12 px-4 py-18 sm:px-6 sm:py-24 lg:grid-cols-[1.08fr_0.92fr] lg:px-8">
          <div>
            <div className="inline-flex items-center gap-2 rounded-full border border-[#d98a45]/40 bg-[#d98a45]/12 px-3.5 py-1 text-xs font-medium text-[#f2cfa8]">
              Trust Layer for Financial AI · Proof of Concept
            </div>

            <h1 className="mt-6 text-4xl font-semibold tracking-tight text-white sm:text-5xl sm:leading-[1.1]">
              Every financial answer.{" "}
              <span className="text-[#e0a263]">Backed by evidence.</span>
            </h1>

            <p className="mt-5 max-w-xl text-base leading-relaxed text-[#cfd9d5] sm:text-lg">
              A proof of concept for a financial AI that{" "}
              <span className="font-semibold text-white">never makes up numbers</span>. The LLM
              never writes a single digit — deterministic code computes every rupee, cites the exact
              PDF bounding box, and refuses to guess when rules or inputs are missing.
            </p>

            <div className="mt-8 flex flex-wrap items-center gap-3">
              <Link
                to="/login"
                className="inline-flex items-center gap-2 rounded-md bg-[#d98a45] px-5 py-2.5 text-sm font-semibold text-[#141817] transition-colors hover:bg-[#e59a58]"
              >
                Sign In &amp; Try Live Demo
                <ArrowRight className="h-4 w-4" />
              </Link>
              <a
                href="#problem"
                className="inline-flex items-center gap-2 rounded-md border border-white/25 px-5 py-2.5 text-sm font-medium text-white transition-colors hover:bg-white/10"
              >
                See the 4 Hidden Answers
              </a>
            </div>

            <div className="mt-8 flex flex-wrap items-center gap-x-6 gap-y-2 text-xs text-[#b8c6c0]">
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="h-3.5 w-3.5 text-[#7cc69d]" />
                Zero unverified token streaming
              </span>
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="h-3.5 w-3.5 text-[#7cc69d]" />
                Works when LLM is offline
              </span>
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="h-3.5 w-3.5 text-[#7cc69d]" />
                Family &amp; member isolation
              </span>
            </div>
          </div>

          {/* Crisp Solid Answer Card Preview */}
          <div className="rounded-xl border border-[#e6e3dc] bg-white text-[#141817] shadow-xl shadow-black/25">
            <div className="flex items-center justify-between rounded-t-xl border-b border-[#e6e3dc] bg-[#f7f6f2] px-5 py-3">
              <div className="flex items-center gap-2">
                <StatusBadge status="ESTIMATE" />
                <span className="font-mono text-[11px] font-medium text-[#4a534f]">
                  MOVE_FD_TAX
                </span>
              </div>
              <span className="text-[11px] font-semibold text-[#10372e]">Worked Example</span>
            </div>

            <div className="p-5">
              <p className="text-xs font-medium text-[#6b7370]">
                Question (with recipient &amp; date)
              </p>
              <p className="mt-1 text-sm font-medium text-[#141817]">
                “How much tax will I save if I move my ₹5 lakh FD to Kamala on 1 Jan 2027?”
              </p>

              <div className="mt-4 rounded-lg bg-[#10372e] p-4 text-white">
                <p className="text-[11px] font-medium uppercase tracking-wider text-[#f2cfa8]">
                  Deterministic Engine Output
                </p>
                <p className="mt-1 text-base font-semibold tabular-nums">
                  Full-year difference: ₹9,230 · TY 2026-27: ₹2,307.50
                </p>
              </div>

              <div className="mt-4 flex gap-1.5 border-b border-[#e6e3dc] pb-2.5">
                {(Object.keys(RECEIPT_TABS) as (keyof typeof RECEIPT_TABS)[]).map((key) => (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setReceiptTab(key)}
                    className={`rounded-md px-2.5 py-1 font-mono text-[11px] font-medium transition-colors ${
                      receiptTab === key
                        ? "bg-[#10372e] text-white"
                        : "bg-[#f0eee8] text-[#4a534f] hover:bg-[#e6e3dc]"
                    }`}
                  >
                    {RECEIPT_TABS[key].label}
                  </button>
                ))}
              </div>

              <div className="mt-3 rounded-lg border border-[#e6e3dc] bg-[#f7f6f2] p-3.5">
                <div className="flex items-center gap-2 text-xs font-semibold text-[#10372e]">
                  <ReceiptIcon className="h-3.5 w-3.5 text-[#b86b2b]" />
                  <span>{receipt.title}</span>
                </div>
                <dl className="mt-2.5 divide-y divide-[#e6e3dc] text-xs">
                  {receipt.rows.map(([k, v]) => (
                    <div key={k} className="flex justify-between gap-4 py-1.5">
                      <dt className="text-[#6b7370]">{k}</dt>
                      <dd className="tabular-nums font-semibold text-[#141817]">{v}</dd>
                    </div>
                  ))}
                </dl>
              </div>

              <div className="mt-3 flex items-center gap-1.5 rounded-md border border-[#ebd2ba] bg-[#fbf3eb] px-3 py-1.5 text-[11px] font-medium text-[#7c4617]">
                <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-[#b86b2b]" />
                Net benefit incomplete: bank held-period rate missing.
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Problem Statement Section */}
      <section id="problem" className="border-b border-[#e6e3dc] bg-[#f7f6f2] py-20">
        <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
          <div className="max-w-2xl">
            <p className="text-xs font-semibold uppercase tracking-widest text-[#b86b2b]">
              Problem Statement
            </p>
            <h2 className="mt-2.5 text-3xl font-semibold tracking-tight text-[#141817]">
              One casual question hides four different tax answers.
            </h2>
            <p className="mt-3 text-base text-[#4a534f]">
              Ask a generic chatbot{" "}
              <span className="font-semibold text-[#141817]">
                “How much tax will I save if I move this FD?”
              </span>{" "}
              and it guesses an answer. Centsure treats “move” as an underspecified scenario and
              clarifies before computing.
            </p>
          </div>

          <div className="mt-10 grid gap-6 lg:grid-cols-[330px_1fr]">
            <div className="space-y-2" role="tablist" aria-label="Four meanings of move">
              {MOVE_SCENARIOS.map((sc, idx) => {
                const active = idx === scenarioIdx;
                return (
                  <button
                    key={sc.id}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => setScenarioIdx(idx)}
                    className={`flex w-full items-center justify-between rounded-lg border px-4 py-3.5 text-left text-sm font-medium transition-colors ${
                      active
                        ? "border-[#10372e] bg-[#10372e] text-white"
                        : "border-[#e6e3dc] bg-white text-[#141817] hover:border-[#c9c4b8]"
                    }`}
                  >
                    <span>{sc.label}</span>
                    <ArrowRight className={`h-4 w-4 ${active ? "opacity-100" : "opacity-35"}`} />
                  </button>
                );
              })}
            </div>

            <div
              className={`flex flex-col justify-between rounded-xl border p-6 sm:p-8 ${scenario.border} ${scenario.tint}`}
            >
              <div>
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <StatusBadge status={scenario.badge} />
                  <span className="rounded bg-white/80 px-2.5 py-1 font-mono text-xs text-[#4a534f]">
                    {scenario.citation}
                  </span>
                </div>
                <div className={`mt-5 h-1 w-14 rounded-full ${scenario.bar}`} />
                <h3 className="mt-3 text-2xl font-semibold tabular-nums tracking-tight text-[#141817]">
                  {scenario.headline}
                </h3>
                <p className="mt-3 text-base leading-relaxed text-[#4a534f]">{scenario.summary}</p>
              </div>

              <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-black/8 pt-4 text-xs text-[#4a534f]">
                <span>
                  {scenario.badge === "UNSUPPORTED"
                    ? "Honest abstention beats plausible fabrication."
                    : "Derived deterministically from scoped records + rules."}
                </span>
                <Link to="/login" className="font-semibold text-[#10372e] hover:underline">
                  Try in Copilot →
                </Link>
              </div>
            </div>
          </div>

          <div className="mt-14">
            <h3 className="text-xs font-semibold uppercase tracking-widest text-[#6b7370]">
              Five traps plain chatbots fall into
            </h3>
            <div className="mt-4 grid gap-px overflow-hidden rounded-xl border border-[#e6e3dc] bg-[#e6e3dc] sm:grid-cols-2 lg:grid-cols-5">
              {FIVE_TRAPS.map((t) => (
                <div key={t.num} className="bg-white p-5">
                  <span className="font-mono text-xs font-semibold text-[#b86b2b]">{t.num}</span>
                  <h4 className="mt-2 text-sm font-semibold text-[#141817]">{t.title}</h4>
                  <p className="mt-1.5 text-xs leading-relaxed text-[#4a534f]">{t.body}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* How It Works & Numbers by Reference */}
      <section id="how-it-works" className="border-b border-[#e6e3dc] bg-white py-20">
        <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
          <div className="max-w-2xl">
            <p className="text-xs font-semibold uppercase tracking-widest text-[#10372e]">
              How It Works
            </p>
            <h2 className="mt-2.5 text-3xl font-semibold tracking-tight text-[#141817]">
              Numbers by reference. Not by guessing.
            </h2>
            <p className="mt-3 text-base text-[#4a534f]">
              One modular monolith: FastAPI, SQLite + FTS5, PyMuPDF, local ONNX embeddings, and a
              pure Python calculation engine. The LLM never touches arithmetic.
            </p>
          </div>

          <div className="mt-10 grid gap-4 md:grid-cols-3">
            <div className="rounded-xl border border-[#e6e3dc] bg-[#f7f6f2] p-5">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-[#6b7370]">
                1. Sent to LLM Writer (Zero Digits)
              </p>
              <pre className="mt-3 overflow-x-auto rounded-lg bg-[#0d2b24] p-3.5 font-mono text-[11px] leading-relaxed text-[#d7e3de]">
{`{
  "id": "c1",
  "label": "Full-year tax diff",
  "kind": "money"
}`}
              </pre>
            </div>
            <div className="rounded-xl border border-[#ebd2ba] bg-[#fbf3eb] p-5">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-[#8f501b]">
                2. LLM Draft (Placeholders Only)
              </p>
              <div className="mt-3 rounded-lg border border-[#ebd2ba] bg-white p-3.5 font-mono text-xs leading-relaxed text-[#141817]">
                Gifting this deposit could lower tax by{" "}
                <span className="rounded bg-[#b86b2b] px-1.5 py-0.5 font-semibold text-white">
                  {"{{c1}}"}
                </span>{" "}
                over a full year{" "}
                <span className="rounded bg-[#f0eee8] px-1.5 py-0.5 text-[#141817]">[f1]</span>.
              </div>
            </div>
            <div className="rounded-xl border border-[#c2e0cf] bg-[#eaf5ef] p-5">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-[#146c43]">
                3. Rendered After V1–V9 Pass
              </p>
              <div className="mt-3 rounded-lg border border-[#c2e0cf] bg-white p-3.5 text-sm leading-relaxed text-[#141817]">
                Gifting this deposit could lower tax by{" "}
                <span className="rounded bg-[#10372e] px-1.5 py-0.5 font-semibold tabular-nums text-white">
                  ₹9,230
                </span>{" "}
                over a full year{" "}
                <span className="rounded border border-[#c2e0cf] bg-[#eaf5ef] px-1.5 py-0.5 font-mono text-[11px] font-semibold text-[#10372e]">
                  [f1]
                </span>
                .
              </div>
            </div>
          </div>

          <div className="mt-12 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {PIPELINE_STEPS.map(({ step, title, icon: Icon, desc }) => (
              <div
                key={step}
                className="rounded-xl border border-[#e6e3dc] bg-white p-6 transition-colors hover:border-[#10372e]/40"
              >
                <div className="flex items-center justify-between">
                  <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-[#eaf3f0] text-[#10372e]">
                    <Icon className="h-5 w-5" />
                  </div>
                  <span className="font-mono text-xs font-semibold text-[#b86b2b]">{step}</span>
                </div>
                <h3 className="mt-4 text-sm font-semibold text-[#141817]">{title}</h3>
                <p className="mt-1.5 text-sm leading-relaxed text-[#4a534f]">{desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Verifier V1-V9 Section */}
      <section id="verifier" className="border-b border-[#e6e3dc] bg-[#f7f6f2] py-20">
        <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div className="max-w-2xl">
              <p className="text-xs font-semibold uppercase tracking-widest text-[#b86b2b]">
                Trust Layer
              </p>
              <h2 className="mt-2.5 text-3xl font-semibold tracking-tight text-[#141817]">
                Nine deterministic checks before a single word renders.
              </h2>
            </div>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-[#c2e0cf] bg-[#eaf5ef] px-3.5 py-1.5 text-xs font-semibold text-[#146c43]">
              <SearchCheck className="h-4 w-4" />
              Failed drafts are never shown
            </span>
          </div>

          <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {VERIFIER_CHECKS.map((chk) => (
              <div
                key={chk.id}
                className="flex items-start gap-3.5 rounded-lg border border-[#e6e3dc] bg-white p-4"
              >
                <span className="shrink-0 rounded bg-[#10372e] px-2 py-1 font-mono text-xs font-semibold text-white">
                  {chk.id}
                </span>
                <div>
                  <h3 className="text-sm font-semibold text-[#141817]">{chk.title}</h3>
                  <p className="mt-1 text-xs leading-relaxed text-[#4a534f]">{chk.desc}</p>
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Evaluation Showcase — Solid Deep Forest Band */}
      <section id="evaluation" className="bg-[#0d2b24] py-20 text-white">
        <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div className="max-w-2xl">
              <p className="text-xs font-semibold uppercase tracking-widest text-[#e0a263]">
                Measured Verification
              </p>
              <h2 className="mt-2.5 text-3xl font-semibold tracking-tight text-white">
                Honest metrics with Wilson confidence bounds.
              </h2>
              <p className="mt-2 text-sm text-[#c7d3ce]">
                Recorded offline results only —{" "}
                <span className="font-mono font-semibold text-white">LLM_ENABLED=false</span>{" "}
                against clearly labelled{" "}
                <span className="font-mono font-semibold text-[#f2cfa8]">
                  test-fixture-ty2026-27
                </span>{" "}
                rules. Live Groq &amp; owner held-out runs remain pending.
              </p>
            </div>
            <Link
              to="/login"
              className="inline-flex items-center gap-1.5 rounded-md border border-white/25 px-4 py-2 text-sm font-medium text-white hover:bg-white/10"
            >
              <FlaskConical className="h-4 w-4 text-[#e0a263]" />
              Open Evaluation Lab
            </Link>
          </div>

          <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
            {[
              { label: "Confidently Wrong (Dev)", value: "0 / 52", note: "95% Wilson CI: 0.0% – 6.9%", bar: "bg-[#7cc69d]" },
              { label: "Fault Mutations Caught", value: "220 / 220", note: "95% Wilson CI: 98.3% – 100%", bar: "bg-[#d98a45]" },
              { label: "Abstention Accuracy (Dev)", value: "18 / 18", note: "Over-abstention: 0 / 34", bar: "bg-[#7cb5d6]" },
              { label: "Automated Backend Tests", value: "121", note: "Offline p95 latency: 7.8 ms", bar: "bg-[#e7e5df]" },
            ].map((m) => (
              <div key={m.label} className="rounded-xl border border-white/12 bg-white/5 p-6">
                <p className="text-xs font-medium uppercase tracking-wide text-[#c7d3ce]">
                  {m.label}
                </p>
                <p className="mt-2 text-3xl font-semibold tabular-nums text-white">{m.value}</p>
                <div className={`mt-3 h-1 w-12 rounded-full ${m.bar}`} />
                <p className="mt-2.5 text-xs tabular-nums text-[#b8c6c0]">{m.note}</p>
              </div>
            ))}
          </div>

          <div className="mt-6 flex items-start gap-3 rounded-lg border border-[#d98a45]/35 bg-[#d98a45]/10 px-4 py-3 text-xs leading-relaxed text-[#f6e3ce]">
            <Ban className="mt-0.5 h-4 w-4 shrink-0 text-[#e0a263]" />
            <span>
              <strong>Why we never claim “zero hallucinations”:</strong> even 0 failures across 52
              offline dev cases carries a 95% Wilson upper bound of 6.88%. Verifier checks secure
              numbers, references, and scope — free-text reasoning still requires human review and
              independent held-out testing.
            </span>
          </div>
        </div>
      </section>

      {/* Tech Stack Section */}
      <section id="tech-stack" className="border-b border-[#e6e3dc] bg-white py-20">
        <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
          <div className="max-w-2xl">
            <p className="text-xs font-semibold uppercase tracking-widest text-[#10372e]">
              Tech Stack
            </p>
            <h2 className="mt-2.5 text-3xl font-semibold tracking-tight text-[#141817]">
              Lean, auditable, free-tier friendly.
            </h2>
            <p className="mt-3 text-base text-[#4a534f]">
              No PyTorch, no vector-database ops, no microservices. Exact pinned lockfiles and
              automated secrets scanning on every commit.
            </p>
          </div>

          <div className="mt-8 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
            {TECH_STACK.map(({ group, icon: Icon, items }) => (
              <div key={group} className="rounded-xl border border-[#e6e3dc] bg-[#f7f6f2] p-5">
                <div className="flex items-center gap-3">
                  <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-[#10372e] text-white">
                    <Icon className="h-4.5 w-4.5" />
                  </div>
                  <h3 className="text-sm font-semibold text-[#141817]">{group}</h3>
                </div>
                <ul className="mt-4 space-y-2 text-xs text-[#4a534f]">
                  {items.map((item) => (
                    <li key={item} className="flex items-start gap-2">
                      <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#146c43]" />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Final CTA — Solid Warm Stone */}
      <section className="border-b border-[#e6e3dc] bg-[#fbf3eb] py-16">
        <div className="mx-auto max-w-4xl px-4 text-center sm:px-6 lg:px-8">
          <h2 className="text-3xl font-semibold tracking-tight text-[#141817]">
            Test every safeguard live in your browser.
          </h2>
          <p className="mx-auto mt-3 max-w-xl text-sm leading-relaxed text-[#4a534f] sm:text-base">
            Pick a synthetic demo persona, upload the Mehta family PDFs, resolve the FD1 ₹5,00,000
            vs ₹5,50,000 conflict, and click any citation to open its receipt.
          </p>
          <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
            <Link
              to="/login"
              className="inline-flex items-center gap-2 rounded-md bg-[#10372e] px-6 py-3 text-sm font-semibold text-white hover:bg-[#164a3e]"
            >
              Sign In to Live Demo
              <ArrowRight className="h-4 w-4" />
            </Link>
            <a
              href="#how-it-works"
              className="inline-flex items-center gap-2 rounded-md border border-[#d6c2ae] bg-white px-6 py-3 text-sm font-medium text-[#141817] hover:bg-[#f7f6f2]"
            >
              Review Architecture
            </a>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="bg-white py-8">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-4 text-xs text-[#6b7370] sm:px-6 lg:px-8">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-[#10372e]" />
            <span className="font-semibold text-[#141817]">Centsure</span>
            <span>· Proof of concept for evidence-backed financial AI</span>
          </div>
          <div className="flex items-center gap-4">
            <span className="inline-flex items-center gap-1">
              <GitBranch className="h-3.5 w-3.5" />
              Synthetic data only · Not financial advice
            </span>
          </div>
        </div>
      </footer>
    </div>
  );
}
