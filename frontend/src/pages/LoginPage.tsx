import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Lock,
  ShieldCheck,
  Users,
} from "lucide-react";
import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../lib/auth";

const PERSONA_META: Record<
  string,
  {
    subtitle: string;
    scope: string;
    avatarBg: string;
    ring: string;
    badge: string;
    badgeClass: string;
  }
> = {
  mehta_head: {
    subtitle: "Primary holder · Salary ₹21L · New regime",
    scope: "Sees full Mehta family holdings (₹58L when promoted)",
    avatarBg: "bg-[#10372e]",
    ring: "border-[#10372e] bg-[#eaf3f0]",
    badge: "Family Head",
    badgeClass: "bg-[#eaf3f0] text-[#10372e] border-[#c2dcd3]",
  },
  mehta_priya: {
    subtitle: "Spouse · Holds FD2 & MF folio",
    scope: "Scoped strictly to Priya's own holdings",
    avatarBg: "bg-[#244f75]",
    ring: "border-[#244f75] bg-[#eef4f9]",
    badge: "Member",
    badgeClass: "bg-[#eef4f9] text-[#244f75] border-[#cbdbe8]",
  },
  mehta_kamala: {
    subtitle: "Mother, age 68 · Pension ₹4L · Senior citizen",
    scope: "Scoped strictly to Kamala's FD3 (₹12L)",
    avatarBg: "bg-[#b86b2b]",
    ring: "border-[#b86b2b] bg-[#fbf3eb]",
    badge: "Senior Member",
    badgeClass: "bg-[#fbf3eb] text-[#8f501b] border-[#ebd2ba]",
  },
  iyer_head: {
    subtitle: "Separate household · Isolation test fixture",
    scope: "Cannot view or query any Mehta family document",
    avatarBg: "bg-[#9e2a2b]",
    ring: "border-[#9e2a2b] bg-[#fbecec]",
    badge: "Isolated Family",
    badgeClass: "bg-[#fbecec] text-[#9e2a2b] border-[#e8c5c5]",
  },
};

function initials(name: string): string {
  return name
    .split(/\s+/)
    .map((p) => p[0] || "")
    .join("")
    .slice(0, 2)
    .toUpperCase();
}

export function LoginPage() {
  const { personas, persona: current, switchPersona, ready, error } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const redirectTo = (location.state as { from?: string } | null)?.from || "/app";

  const [selectedId, setSelectedId] = useState<string>(current?.persona_id || "mehta_head");
  const [submitting, setSubmitting] = useState(false);
  const [submitErr, setSubmitErr] = useState<string | null>(null);

  const handleSignIn = async (personaId: string) => {
    setSubmitting(true);
    setSubmitErr(null);
    try {
      await switchPersona(personaId);
      navigate(redirectTo, { replace: true });
    } catch (e) {
      setSubmitErr(e instanceof Error ? e.message : "Login failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#f7f6f2] lg:grid lg:grid-cols-[1.02fr_1fr]">
      {/* Solid Deep Forest Brand Panel */}
      <div className="hero-grid-bg relative flex flex-col justify-between bg-[#0d2b24] px-8 py-10 text-white lg:px-14 lg:py-12">
        <div className="flex items-center justify-between">
          <Link to="/" className="inline-flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-md bg-[#b86b2b] text-white">
              <ShieldCheck className="h-5 w-5" aria-hidden="true" />
            </div>
            <span className="text-lg font-semibold tracking-tight">Centsure</span>
          </Link>
          <Link
            to="/"
            className="inline-flex items-center gap-1.5 rounded-md border border-white/20 px-3 py-1 text-xs font-medium text-[#d7e3de] hover:bg-white/10"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Home
          </Link>
        </div>

        <div className="my-12 max-w-md lg:my-0">
          <p className="text-xs font-semibold uppercase tracking-widest text-[#e0a263]">
            Tenant-Scoped Demo Access
          </p>
          <h1 className="mt-4 text-3xl font-semibold tracking-tight sm:text-4xl sm:leading-tight">
            Sign in to test real{" "}
            <span className="text-[#e0a263]">family &amp; member isolation.</span>
          </h1>
          <p className="mt-4 text-sm leading-relaxed text-[#cfd9d5]">
            Every persona receives a server-signed HMAC Bearer token. Family heads see the full
            household; members see only their own records; the Iyer family receives 404 on every
            Mehta resource.
          </p>

          <ul className="mt-7 space-y-3 text-xs text-[#dce6e2]">
            <li className="flex items-center gap-2.5">
              <CheckCircle2 className="h-4 w-4 shrink-0 text-[#7cc69d]" />
              No passwords or real banking credentials required
            </li>
            <li className="flex items-center gap-2.5">
              <CheckCircle2 className="h-4 w-4 shrink-0 text-[#7cc69d]" />
              Server derives family_id strictly from the signed token
            </li>
            <li className="flex items-center gap-2.5">
              <CheckCircle2 className="h-4 w-4 shrink-0 text-[#7cc69d]" />
              Switch personas anytime to verify cross-family 404s
            </li>
          </ul>
        </div>

        <div className="flex items-center gap-2 rounded-md border border-white/15 bg-white/5 px-3.5 py-2.5 text-[11px] text-[#c7d3ce]">
          <Lock className="h-3.5 w-3.5 shrink-0 text-[#e0a263]" />
          Synthetic demo identities only · Never upload real personal financial statements.
        </div>
      </div>

      {/* Right Persona Selector Panel */}
      <div className="flex items-center justify-center px-6 py-10 sm:px-10 lg:px-14">
        <div className="w-full max-w-md">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-widest text-[#b86b2b]">
            <Users className="h-3.5 w-3.5" />
            Choose Demo Persona
          </div>
          <h2 className="mt-2 text-2xl font-semibold tracking-tight text-[#141817]">
            Enter Centsure Workspace
          </h2>
          <p className="mt-1 text-sm text-[#4a534f]">
            Pick an identity to issue a signed session token and launch the app.
          </p>

          {(error || submitErr) && (
            <div className="mt-4 rounded-md border border-[#e8c5c5] bg-[#fbecec] px-4 py-3 text-sm text-[#9e2a2b]">
              {submitErr || error}
            </div>
          )}

          <div className="mt-6 space-y-2.5" role="radiogroup" aria-label="Demo personas">
            {!ready && (
              <p className="py-6 text-center text-sm text-[#6b7370]">
                Connecting to Centsure backend…
              </p>
            )}
            {ready &&
              personas.map((p) => {
                const meta = PERSONA_META[p.persona_id] || {
                  subtitle: `${p.family_id} · ${p.role}`,
                  scope: p.role === "head" ? "Full family scope" : "Member scope",
                  avatarBg: "bg-[#10372e]",
                  ring: "border-[#10372e] bg-[#eaf3f0]",
                  badge: p.role,
                  badgeClass: "bg-[#f0eee8] text-[#4a534f] border-[#e6e3dc]",
                };
                const selected = selectedId === p.persona_id;
                return (
                  <button
                    key={p.persona_id}
                    type="button"
                    role="radio"
                    aria-checked={selected}
                    onClick={() => setSelectedId(p.persona_id)}
                    onDoubleClick={() => void handleSignIn(p.persona_id)}
                    className={`flex w-full items-start gap-3.5 rounded-lg border-2 p-4 text-left transition-colors ${
                      selected
                        ? meta.ring
                        : "border-[#e6e3dc] bg-white hover:border-[#cfc9bc]"
                    }`}
                  >
                    <div
                      className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-md text-sm font-semibold text-white ${meta.avatarBg}`}
                    >
                      {initials(p.display_name)}
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-sm font-semibold text-[#141817]">
                          {p.display_name}
                        </span>
                        <span
                          className={`rounded border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${meta.badgeClass}`}
                        >
                          {meta.badge}
                        </span>
                      </div>
                      <p className="mt-0.5 text-xs text-[#4a534f]">{meta.subtitle}</p>
                      <p className="mt-1 text-[11px] font-medium text-[#6b7370]">{meta.scope}</p>
                    </div>
                  </button>
                );
              })}
          </div>

          <button
            type="button"
            disabled={!ready || submitting || !selectedId}
            onClick={() => void handleSignIn(selectedId)}
            className="mt-6 flex w-full items-center justify-center gap-2 rounded-md bg-[#10372e] px-5 py-3 text-sm font-semibold text-white transition-colors hover:bg-[#164a3e] disabled:opacity-50"
          >
            {submitting ? "Signing in…" : "Sign in & Open Workspace"}
            <ArrowRight className="h-4 w-4" />
          </button>

          <p className="mt-4 text-center text-[11px] text-[#6b7370]">
            Session token is stored locally in your browser. Not production authentication.
          </p>
        </div>
      </div>
    </div>
  );
}
