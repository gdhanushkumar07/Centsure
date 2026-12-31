import {
  FileText,
  FlaskConical,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquareText,
  Settings,
  ShieldCheck,
  TableProperties,
  X,
} from "lucide-react";
import { useState } from "react";
import type { ReactNode } from "react";
import { Link, NavLink, useNavigate } from "react-router-dom";
import { useAuth } from "../lib/auth";

const NAV_ITEMS = [
  { to: "/app", label: "Overview", icon: LayoutDashboard },
  { to: "/app/documents", label: "Documents", icon: FileText },
  { to: "/app/records", label: "Records", icon: TableProperties },
  { to: "/app/copilot", label: "Copilot", icon: MessageSquareText },
  { to: "/app/eval", label: "Evaluation Lab", icon: FlaskConical },
  { to: "/app/settings", label: "Settings", icon: Settings },
];

export function Layout({ children }: { children: ReactNode }) {
  const { persona, personas, switchPersona, logout } = useAuth();
  const navigate = useNavigate();
  const [mobileOpen, setMobileOpen] = useState(false);

  const sidebarContent = (
    <div className="flex h-full flex-col bg-[#0d2b24] text-white">
      <div className="flex h-16 items-center justify-between border-b border-white/10 px-5">
        <Link to="/" className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-md bg-[#b86b2b] text-white">
            <ShieldCheck className="h-4.5 w-4.5" aria-hidden="true" />
          </div>
          <div>
            <p className="text-sm font-semibold tracking-tight text-white">Centsure</p>
            <p className="text-[11px] leading-none text-[#e0a263]">Evidence-backed AI</p>
          </div>
        </Link>
        <button
          type="button"
          onClick={() => setMobileOpen(false)}
          className="rounded-md p-1.5 text-[#b8c6c0] hover:bg-white/10 hover:text-white lg:hidden"
          aria-label="Close navigation menu"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <nav className="flex-1 space-y-1 px-3 py-4" aria-label="Main navigation">
        {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            end={to === "/app"}
            onClick={() => setMobileOpen(false)}
            className={({ isActive }) =>
              `flex items-center gap-2.5 rounded-md border-l-2 px-3 py-2 text-sm font-medium transition-colors ${
                isActive
                  ? "border-[#d98a45] bg-white/10 text-white"
                  : "border-transparent text-[#c7d3ce] hover:bg-white/6 hover:text-white"
              }`
            }
          >
            <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>

      <div className="border-t border-white/10 p-4">
        <label
          htmlFor="sidebar-persona"
          className="block text-[10px] font-semibold uppercase tracking-wider text-[#9db0a8]"
        >
          Active demo persona
        </label>
        <select
          id="sidebar-persona"
          value={persona?.persona_id || ""}
          onChange={(e) => {
            if (e.target.value) void switchPersona(e.target.value);
          }}
          className="mt-1.5 w-full rounded-md border border-white/15 bg-[#12382f] px-2.5 py-1.5 text-xs font-medium text-white focus:border-[#d98a45] focus:outline-none"
        >
          {personas.map((p) => (
            <option key={p.persona_id} value={p.persona_id} className="bg-[#0d2b24] text-white">
              {p.display_name} ({p.role})
            </option>
          ))}
        </select>
        {persona && (
          <p className="mt-1.5 text-[11px] text-[#9db0a8]">
            Scope: {persona.role === "head" ? "Full family" : "Own holdings only"}
          </p>
        )}
        <div className="mt-3 flex items-center justify-between gap-2 border-t border-white/10 pt-2.5">
          <Link to="/" className="text-xs font-medium text-[#e0a263] hover:text-[#f2cfa8]">
            ← Showcase
          </Link>
          <button
            type="button"
            onClick={() => {
              logout();
              navigate("/login");
            }}
            className="inline-flex items-center gap-1 rounded px-2 py-1 text-xs font-medium text-[#c7d3ce] hover:bg-white/10 hover:text-white"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign out
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-[#f7f6f2] text-[#141817] lg:grid lg:grid-cols-[252px_1fr]">
      <aside className="hidden lg:sticky lg:top-0 lg:block lg:h-screen">{sidebarContent}</aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div
            className="fixed inset-0 bg-[#0d2b24]/50 backdrop-blur-[1px]"
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
          />
          <div className="relative z-50 w-64 max-w-[82vw]">{sidebarContent}</div>
        </div>
      )}

      <div className="flex min-w-0 flex-col">
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between border-b border-[#e6e3dc] bg-white px-4 sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="rounded-md p-1.5 text-[#4a534f] hover:bg-[#f7f6f2] lg:hidden"
              aria-label="Open navigation menu"
            >
              <Menu className="h-5 w-5" />
            </button>
            <span className="text-sm font-medium text-[#141817]">
              {persona ? persona.display_name : "Signed out"}
            </span>
            {persona && (
              <span className="rounded border border-[#c2dcd3] bg-[#eaf3f0] px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-[#10372e]">
                {persona.role}
              </span>
            )}
          </div>
          <span className="rounded border border-[#ebd2ba] bg-[#fbf3eb] px-2.5 py-0.5 text-[11px] font-medium tracking-wide text-[#8f501b]">
            SYNTHETIC DEMO · NOT ADVICE
          </span>
        </header>

        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6 lg:px-8">
          {children}
        </main>
      </div>
    </div>
  );
}
