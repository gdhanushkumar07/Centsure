import {
  AlertTriangle,
  Ban,
  CheckCircle2,
  Clock,
  HelpCircle,
  Info,
  XCircle,
} from "lucide-react";

const BADGE_STYLES: Record<string, { bg: string; text: string; border: string; icon: typeof CheckCircle2; label?: string }> = {
  VERIFIED: {
    bg: "bg-emerald-50",
    text: "text-emerald-800",
    border: "border-emerald-200",
    icon: CheckCircle2,
    label: "Verified",
  },
  ready: {
    bg: "bg-emerald-50",
    text: "text-emerald-800",
    border: "border-emerald-200",
    icon: CheckCircle2,
    label: "Ready",
  },
  passed: {
    bg: "bg-emerald-50",
    text: "text-emerald-800",
    border: "border-emerald-200",
    icon: CheckCircle2,
    label: "Passed",
  },
  confirmed: {
    bg: "bg-emerald-50",
    text: "text-emerald-800",
    border: "border-emerald-200",
    icon: CheckCircle2,
    label: "Confirmed",
  },
  corrected: {
    bg: "bg-sky-50",
    text: "text-sky-800",
    border: "border-sky-200",
    icon: Info,
    label: "Corrected",
  },
  ESTIMATE: {
    bg: "bg-sky-50",
    text: "text-sky-800",
    border: "border-sky-200",
    icon: Info,
    label: "Estimate",
  },
  extracted: {
    bg: "bg-slate-100",
    text: "text-slate-700",
    border: "border-slate-200",
    icon: Clock,
    label: "Extracted",
  },
  uploaded: {
    bg: "bg-slate-100",
    text: "text-slate-700",
    border: "border-slate-200",
    icon: Clock,
    label: "Uploaded",
  },
  NEEDS_INPUT: {
    bg: "bg-amber-50",
    text: "text-amber-900",
    border: "border-amber-200",
    icon: HelpCircle,
    label: "Needs input",
  },
  needs_review: {
    bg: "bg-amber-50",
    text: "text-amber-900",
    border: "border-amber-200",
    icon: AlertTriangle,
    label: "Needs review",
  },
  warning: {
    bg: "bg-amber-50",
    text: "text-amber-900",
    border: "border-amber-200",
    icon: AlertTriangle,
    label: "Warning",
  },
  CONFLICT: {
    bg: "bg-rose-50",
    text: "text-rose-800",
    border: "border-rose-200",
    icon: AlertTriangle,
    label: "Conflict",
  },
  error: {
    bg: "bg-rose-50",
    text: "text-rose-800",
    border: "border-rose-200",
    icon: XCircle,
    label: "Error",
  },
  rejected: {
    bg: "bg-rose-50",
    text: "text-rose-800",
    border: "border-rose-200",
    icon: XCircle,
    label: "Rejected",
  },
  failed: {
    bg: "bg-rose-50",
    text: "text-rose-800",
    border: "border-rose-200",
    icon: XCircle,
    label: "Failed",
  },
  UNSUPPORTED: {
    bg: "bg-slate-100",
    text: "text-slate-700",
    border: "border-slate-300",
    icon: Ban,
    label: "Unsupported",
  },
  open: {
    bg: "bg-rose-50",
    text: "text-rose-800",
    border: "border-rose-200",
    icon: AlertTriangle,
    label: "Open",
  },
  resolved: {
    bg: "bg-emerald-50",
    text: "text-emerald-800",
    border: "border-emerald-200",
    icon: CheckCircle2,
    label: "Resolved",
  },
};

export function StatusBadge({ status }: { status: string }) {
  const cfg = BADGE_STYLES[status] || {
    bg: "bg-slate-100",
    text: "text-slate-700",
    border: "border-slate-200",
    icon: Info,
    label: status,
  };
  const Icon = cfg.icon;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs font-medium whitespace-nowrap ${cfg.bg} ${cfg.text} ${cfg.border}`}
    >
      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>{cfg.label || status}</span>
    </span>
  );
}
