import { useQuery } from "@tanstack/react-query";
import { Calculator, FileText, Scale, X } from "lucide-react";
import { useEffect, useRef } from "react";
import { api } from "../api/client";
import { StatusBadge } from "./StatusBadge";

interface ReceiptDrawerProps {
  citationId: string | null;
  onClose: () => void;
  onOpenDocument?: (documentId: string, page?: number, bbox?: number[] | null) => void;
}

export function ReceiptDrawer({ citationId, onClose, onOpenDocument }: ReceiptDrawerProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);

  const query = useQuery({
    queryKey: ["source-receipt", citationId],
    queryFn: () => api.getSource(citationId!),
    enabled: Boolean(citationId),
  });

  useEffect(() => {
    const el = dialogRef.current;
    if (!el) return;
    if (citationId) {
      if (!el.open) el.showModal();
    } else if (el.open) {
      el.close();
    }
  }, [citationId]);

  // Fallback light-dismiss for browsers without HTMLDialogElement.prototype.closedBy (Safari).
  useEffect(() => {
    const el = dialogRef.current;
    if (!el || "closedBy" in HTMLDialogElement.prototype) return;
    const isOutside = (e: PointerEvent) => {
      const r = el.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    let pressedOutside = false;
    const onDown = (e: PointerEvent) => {
      pressedOutside = isOutside(e);
    };
    const onUp = (e: PointerEvent) => {
      if (pressedOutside && isOutside(e)) el.close();
    };
    el.addEventListener("pointerdown", onDown);
    el.addEventListener("pointerup", onUp);
    return () => {
      el.removeEventListener("pointerdown", onDown);
      el.removeEventListener("pointerup", onUp);
    };
  }, []);

  const snap = query.data?.snapshot as Record<string, unknown> | undefined;
  const steps = (snap?.steps as { label: string; expression: string; value?: string }[]) || [];
  const docId = typeof snap?.document_id === "string" ? snap.document_id : null;
  const page = typeof snap?.page === "number" ? snap.page : 1;
  const bbox = Array.isArray(snap?.bbox) ? (snap.bbox as number[]) : null;

  return (
    <dialog
      ref={dialogRef}
      className="receipt-drawer"
      aria-labelledby="receipt-drawer-title"
      onClose={onClose}
      {...({ closedby: "any" } as Record<string, string>)}
    >
      <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
        <div>
          <h1 id="receipt-drawer-title" className="text-sm font-semibold text-slate-900">
            Evidence Receipt
          </h1>
          {query.data && (
            <p className="mt-0.5 text-xs text-slate-500">
              Marker <span className="font-mono font-medium text-slate-700">[{query.data.marker}]</span>
              {" · "}
              {query.data.kind}
            </p>
          )}
        </div>
        <button
          type="button"
          onClick={() => dialogRef.current?.close()}
          className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-[#0f2544]"
          aria-label="Close evidence receipt"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="flex-1 overflow-y-auto px-5 py-5">
        {query.isLoading && (
          <p className="text-sm text-slate-500">Loading immutable receipt snapshot…</p>
        )}
        {query.isError && (
          <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800">
            {(query.error as Error).message || "Receipt could not be loaded."}
          </div>
        )}
        {query.data && snap && (
          <div className="space-y-5">
            {query.data.kind === "field" && (
              <div className="space-y-3">
                <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
                  <FileText className="h-3.5 w-3.5" />
                  Document Field
                </div>
                <dl className="divide-y divide-slate-100 rounded-lg border border-slate-200 bg-slate-50/50 text-sm">
                  <div className="flex justify-between gap-4 px-3.5 py-2.5">
                    <dt className="text-slate-500">Label</dt>
                    <dd className="text-right font-medium text-slate-900">{String(snap.label || "—")}</dd>
                  </div>
                  <div className="flex justify-between gap-4 px-3.5 py-2.5">
                    <dt className="text-slate-500">Recorded value</dt>
                    <dd className="tabular-nums font-semibold text-[#0f2544]">
                      {String(snap.value || "—")}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-4 px-3.5 py-2.5">
                    <dt className="text-slate-500">Document</dt>
                    <dd className="truncate font-mono text-xs text-slate-700">
                      {String(snap.document || "—")}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-4 px-3.5 py-2.5">
                    <dt className="text-slate-500">Page</dt>
                    <dd className="tabular-nums text-slate-800">{String(snap.page ?? 1)}</dd>
                  </div>
                </dl>
                {docId && onOpenDocument && (
                  <button
                    type="button"
                    onClick={() => {
                      dialogRef.current?.close();
                      onOpenDocument(docId, page, bbox);
                    }}
                    className="w-full rounded-md bg-[#0f2544] px-3.5 py-2 text-sm font-medium text-white hover:bg-[#1b3b6b]"
                  >
                    Open highlighted PDF page
                  </button>
                )}
              </div>
            )}

            {query.data.kind === "calculation" && (
              <div className="space-y-3">
                <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
                  <Calculator className="h-3.5 w-3.5" />
                  Deterministic Calculation
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50/50 p-3.5">
                  <p className="text-xs text-slate-500">Formula ID</p>
                  <p className="mt-0.5 font-mono text-xs font-medium text-slate-800">
                    {String(snap.formula_id || query.data.source_id)}
                  </p>
                  <p className="mt-3 text-xs text-slate-500">Result</p>
                  <p className="mt-0.5 text-lg font-semibold tabular-nums text-[#0f2544]">
                    {String(snap.value || "—")}
                  </p>
                </div>
                {steps.length > 0 && (
                  <div className="rounded-lg border border-slate-200">
                    <div className="border-b border-slate-200 bg-slate-50 px-3.5 py-2 text-xs font-medium text-slate-600">
                      Step-by-step trace
                    </div>
                    <ol className="divide-y divide-slate-100 text-sm">
                      {steps.map((s, i) => (
                        <li key={i} className="px-3.5 py-2.5">
                          <div className="flex items-start justify-between gap-3">
                            <span className="font-medium text-slate-800">{s.label}</span>
                            {s.value && (
                              <span className="tabular-nums font-semibold text-slate-900">
                                {s.value}
                              </span>
                            )}
                          </div>
                          <p className="mt-0.5 font-mono text-xs text-slate-500">{s.expression}</p>
                        </li>
                      ))}
                    </ol>
                  </div>
                )}
              </div>
            )}

            {query.data.kind === "rule" && (
              <div className="space-y-3">
                <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
                  <Scale className="h-3.5 w-3.5" />
                  Versioned Tax Rule
                </div>
                <dl className="divide-y divide-slate-100 rounded-lg border border-slate-200 bg-slate-50/50 text-sm">
                  <div className="flex justify-between gap-4 px-3.5 py-2.5">
                    <dt className="text-slate-500">Rule ID</dt>
                    <dd className="font-mono text-xs text-slate-900">{String(snap.rule_id || "—")}</dd>
                  </div>
                  <div className="flex justify-between gap-4 px-3.5 py-2.5">
                    <dt className="text-slate-500">Section</dt>
                    <dd className="font-medium text-slate-900">{String(snap.section || "—")}</dd>
                  </div>
                  <div className="flex items-center justify-between gap-4 px-3.5 py-2.5">
                    <dt className="text-slate-500">Verification</dt>
                    <dd>
                      {snap.verified_by ? (
                        <StatusBadge status="VERIFIED" />
                      ) : (
                        <StatusBadge status="warning" />
                      )}
                    </dd>
                  </div>
                </dl>
              </div>
            )}

            {query.data.kind === "chunk" && (
              <div className="space-y-3">
                <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
                  <FileText className="h-3.5 w-3.5" />
                  Document Excerpt (Page {String(snap.page ?? 1)})
                </div>
                <blockquote className="rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-sm leading-relaxed text-slate-700">
                  {String(snap.excerpt || "")}
                </blockquote>
                <p className="text-xs text-slate-500">
                  Free text inside documents is shown as evidence only and cannot override verified
                  numeric calculations.
                </p>
              </div>
            )}
          </div>
        )}
      </div>
    </dialog>
  );
}
