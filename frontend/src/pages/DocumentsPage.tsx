import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Check, Edit3, FileUp, Trash2, UploadCloud, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { ExtractedFieldItem } from "../api/client";
import { PdfViewer } from "../components/PdfViewer";
import { StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../lib/auth";
import { formatDateShort } from "../lib/format";

export function DocumentsPage() {
  const { persona } = useAuth();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [selectedDocId, setSelectedDocId] = useState<string | null>(searchParams.get("doc"));
  const [highlightPage, setHighlightPage] = useState<number>(
    Number(searchParams.get("page")) || 1,
  );
  const [highlightBbox, setHighlightBbox] = useState<number[] | null>(null);
  const [dragging, setDragging] = useState(false);
  const [banner, setBanner] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [editingFieldId, setEditingFieldId] = useState<string | null>(null);
  const [editValue, setEditValue] = useState("");
  const [editReason, setEditReason] = useState("");
  const [resolveReasons, setResolveReasons] = useState<Record<string, string>>({});

  useEffect(() => {
    const docParam = searchParams.get("doc");
    if (docParam) setSelectedDocId(docParam);
  }, [searchParams]);

  const docsQ = useQuery({
    queryKey: ["documents", persona?.persona_id],
    queryFn: () => api.documents(),
    enabled: Boolean(persona),
  });
  const conflictsQ = useQuery({
    queryKey: ["conflicts", persona?.persona_id, "open"],
    queryFn: () => api.conflicts("open"),
    enabled: Boolean(persona),
  });
  const detailQ = useQuery({
    queryKey: ["document-detail", selectedDocId],
    queryFn: () => api.documentDetail(selectedDocId!),
    enabled: Boolean(selectedDocId),
  });

  const invalidateAll = () => {
    void queryClient.invalidateQueries({ queryKey: ["documents"] });
    void queryClient.invalidateQueries({ queryKey: ["document-detail"] });
    void queryClient.invalidateQueries({ queryKey: ["conflicts"] });
    void queryClient.invalidateQueries({ queryKey: ["records"] });
    void queryClient.invalidateQueries({ queryKey: ["overview"] });
  };

  const uploadMut = useMutation({
    mutationFn: (file: File) => api.uploadDocument(file),
    onSuccess: (res) => {
      setBanner({
        kind: "ok",
        text: `Uploaded ${res.document.original_name} (${res.document.doc_type}, status: ${res.document.status}).`,
      });
      setSelectedDocId(res.document.id);
      setSearchParams({ doc: res.document.id });
      invalidateAll();
    },
    onError: (err) => setBanner({ kind: "err", text: (err as Error).message }),
  });

  const promoteMut = useMutation({
    mutationFn: (id: string) => api.promoteDocument(id),
    onSuccess: (res) => {
      setBanner({
        kind: res.blocked_fields.length === 0 ? "ok" : "err",
        text:
          res.blocked_fields.length === 0
            ? "Document promoted cleanly to verified records."
            : `Promotion blocked by ${res.blocked_fields.length} field(s) or open conflict(s).`,
      });
      invalidateAll();
    },
    onError: (err) => setBanner({ kind: "err", text: (err as Error).message }),
  });

  const deleteMut = useMutation({
    mutationFn: (id: string) => api.deleteDocument(id),
    onSuccess: (_res, id) => {
      setBanner({ kind: "ok", text: "Document and derived rows deleted." });
      if (selectedDocId === id) {
        setSelectedDocId(null);
        setSearchParams({});
      }
      invalidateAll();
    },
    onError: (err) => setBanner({ kind: "err", text: (err as Error).message }),
  });

  const reviewMut = useMutation({
    mutationFn: ({
      fieldId,
      action,
      value,
      reason,
    }: {
      fieldId: string;
      action: "confirm" | "correct" | "reject";
      value?: string;
      reason?: string;
    }) => api.reviewField(fieldId, { action, value, reason }),
    onSuccess: () => {
      setEditingFieldId(null);
      setEditValue("");
      setEditReason("");
      setBanner({ kind: "ok", text: "Field review saved to audit log." });
      invalidateAll();
    },
    onError: (err) => setBanner({ kind: "err", text: (err as Error).message }),
  });

  const resolveMut = useMutation({
    mutationFn: ({
      conflictId,
      chosenFieldId,
      reason,
    }: {
      conflictId: string;
      chosenFieldId: string;
      reason: string;
    }) => api.resolveConflict(conflictId, { chosen_field_id: chosenFieldId, reason }),
    onSuccess: () => {
      setBanner({ kind: "ok", text: "Conflict resolved and recorded." });
      invalidateAll();
    },
    onError: (err) => setBanner({ kind: "err", text: (err as Error).message }),
  });

  const handleFiles = (files: FileList | null) => {
    if (!files || !files.length) return;
    setBanner(null);
    uploadMut.mutate(files[0]);
  };

  const focusField = (f: ExtractedFieldItem) => {
    setHighlightPage(f.page_no || 1);
    setHighlightBbox(f.bbox);
  };

  const openConflicts = conflictsQ.data?.conflicts || [];
  const docs = docsQ.data?.documents || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-slate-900">Documents</h1>
          <p className="mt-1 text-sm text-slate-600">
            Upload synthetic PDFs, inspect extracted fields with bounding boxes, and resolve
            conflicts before promoting to records.
          </p>
        </div>
        <button
          type="button"
          onClick={() => fileInputRef.current?.click()}
          className="inline-flex items-center gap-1.5 rounded-md bg-[#0f2544] px-3.5 py-2 text-sm font-medium text-white hover:bg-[#1b3b6b]"
        >
          <FileUp className="h-4 w-4" />
          Upload PDF
        </button>
        <input
          ref={fileInputRef}
          type="file"
          accept="application/pdf,.pdf"
          className="hidden"
          onChange={(e) => {
            handleFiles(e.target.files);
            e.target.value = "";
          }}
        />
      </div>

      {banner && (
        <div
          className={`flex items-center justify-between gap-3 rounded-lg border px-4 py-2.5 text-sm ${
            banner.kind === "ok"
              ? "border-emerald-200 bg-emerald-50 text-emerald-900"
              : "border-rose-200 bg-rose-50 text-rose-900"
          }`}
        >
          <span>{banner.text}</span>
          <button type="button" onClick={() => setBanner(null)} aria-label="Dismiss notice">
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* Dropzone */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          handleFiles(e.dataTransfer.files);
        }}
        className={`rounded-lg border-2 border-dashed px-6 py-7 text-center transition-colors ${
          dragging ? "border-[#0f2544] bg-[#eef2f7]" : "border-slate-300 bg-white"
        }`}
      >
        <UploadCloud className="mx-auto h-7 w-7 text-slate-400" />
        <p className="mt-2 text-sm font-medium text-slate-800">
          {uploadMut.isPending ? "Uploading and extracting…" : "Drop a synthetic PDF here"}
        </p>
        <p className="mt-0.5 text-xs text-slate-500">
          PDF only · Max 5 MB · Max 20 pages · Never upload real personal statements
        </p>
      </div>

      {/* Open Conflicts */}
      {openConflicts.length > 0 && (
        <section className="rounded-lg border border-rose-200 bg-rose-50/40 p-5">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 text-rose-700" />
            <h2 className="text-sm font-semibold text-rose-900">
              Open Conflicts ({openConflicts.length})
            </h2>
          </div>
          <p className="mt-1 text-xs text-rose-800">
            Sources disagree on the same entity. Centsure never auto-resolves conflicts.
          </p>
          <div className="mt-4 space-y-3">
            {openConflicts.map((c) => {
              const reason = resolveReasons[c.id] || "Verified against primary statement.";
              return (
                <div key={c.id} className="rounded-lg border border-rose-200 bg-white p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="font-mono text-xs text-slate-500">{c.entity_key}</p>
                      <p className="text-sm font-semibold text-slate-900">
                        Field: <span className="font-mono">{c.field_name}</span>
                      </p>
                    </div>
                    <StatusBadge status={c.status} />
                  </div>
                  <div className="mt-3 grid gap-3 sm:grid-cols-2">
                    {[c.side_a, c.side_b].map((side, idx) =>
                      side ? (
                        <div
                          key={side.field_id}
                          className="flex items-center justify-between gap-3 rounded-md border border-slate-200 bg-slate-50 px-3 py-2.5"
                        >
                          <div>
                            <p className="text-xs text-slate-500">
                              Source {idx === 0 ? "A" : "B"} · {side.document_name} (p.
                              {side.page_no ?? 1})
                            </p>
                            <p className="mt-0.5 text-sm font-semibold tabular-nums text-slate-900">
                              {side.raw_value || side.normalized_value}
                            </p>
                          </div>
                          <button
                            type="button"
                            onClick={() =>
                              resolveMut.mutate({
                                conflictId: c.id,
                                chosenFieldId: side.field_id,
                                reason,
                              })
                            }
                            className="rounded-md bg-[#0f2544] px-2.5 py-1 text-xs font-medium text-white hover:bg-[#1b3b6b]"
                          >
                            Use this
                          </button>
                        </div>
                      ) : null,
                    )}
                  </div>
                  <input
                    type="text"
                    value={reason}
                    onChange={(e) =>
                      setResolveReasons((prev) => ({ ...prev, [c.id]: e.target.value }))
                    }
                    placeholder="Resolution reason…"
                    aria-label="Conflict resolution reason"
                    className="mt-3 w-full rounded-md border border-slate-300 px-3 py-1.5 text-xs text-slate-800"
                  />
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* Documents table */}
      <div className="overflow-hidden rounded-lg border border-slate-200 bg-white">
        <div tabIndex={0} role="region" aria-label="Uploaded documents table" className="table-wrapper">
          <table className="cs-table cs-stack text-left text-sm">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-500">
                <th scope="col" className="px-4 py-3">Document</th>
                <th scope="col" className="px-4 py-3">Type</th>
                <th scope="col" className="px-4 py-3">Status</th>
                <th scope="col" className="px-4 py-3">As of</th>
                <th scope="col" className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {docs.length === 0 && (
                <tr>
                  <td colSpan={5} className="px-4 py-8 text-center text-slate-500">
                    No documents uploaded yet.
                  </td>
                </tr>
              )}
              {docs.map((d) => (
                <tr
                  key={d.id}
                  className={selectedDocId === d.id ? "bg-[#eef2f7]/60" : "hover:bg-slate-50/60"}
                >
                  <th scope="row" className="px-4 py-3 font-medium text-slate-900">
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedDocId(d.id);
                        setHighlightBbox(null);
                        setHighlightPage(1);
                        setSearchParams({ doc: d.id });
                      }}
                      className="text-left hover:underline"
                    >
                      {d.original_name}
                    </button>
                    {d.status_message && (
                      <p className="mt-0.5 text-xs font-normal text-amber-800">
                        {d.status_message}
                      </p>
                    )}
                  </th>
                  <td data-label="Type" className="px-4 py-3 font-mono text-xs text-slate-600">
                    {d.doc_type}
                  </td>
                  <td data-label="Status" className="px-4 py-3">
                    <StatusBadge status={d.status} />
                  </td>
                  <td data-label="As of" className="px-4 py-3 tabular-nums text-xs text-slate-500">
                    {formatDateShort(d.as_of_date)}
                  </td>
                  <td data-label="Actions" className="px-4 py-3 text-right">
                    <div className="inline-flex items-center gap-2">
                      {d.status !== "ready" && (
                        <button
                          type="button"
                          onClick={() => promoteMut.mutate(d.id)}
                          className="rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                        >
                          Promote
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => deleteMut.mutate(d.id)}
                        className="rounded-md p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-700"
                        aria-label={`Delete ${d.original_name}`}
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Side-by-side PDF viewer and extracted field review */}
      {selectedDocId && detailQ.data && (
        <section className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
          <PdfViewer
            documentId={selectedDocId}
            pageNo={highlightPage}
            highlightBbox={highlightBbox}
          />

          <div className="flex flex-col rounded-lg border border-slate-200 bg-white">
            <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  Extracted Fields · {detailQ.data.document.original_name}
                </h2>
                <p className="text-xs text-slate-500">
                  Click a row to highlight its source box on the PDF.
                </p>
              </div>
              <StatusBadge status={detailQ.data.document.status} />
            </div>
            <div className="max-h-[600px] divide-y divide-slate-100 overflow-y-auto">
              {detailQ.data.records.length === 0 && (
                <p className="px-4 py-8 text-center text-sm text-slate-500">
                  No structured fields extracted for this layout.
                </p>
              )}
              {detailQ.data.records.map((rec) => (
                <div key={rec.id} className="p-4">
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                    {rec.record_type}
                    {rec.entity_key ? ` · ${rec.entity_key}` : ""}
                  </p>
                  <div className="mt-2 space-y-2">
                    {rec.fields.map((f) => {
                      const isEditing = editingFieldId === f.id;
                      return (
                        <div
                          key={f.id}
                          onClick={() => focusField(f)}
                          className="cursor-pointer rounded-md border border-slate-200 bg-slate-50/40 px-3 py-2 hover:border-[#0f2544]/40"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="font-mono text-xs font-medium text-slate-700">
                              {f.name}
                            </span>
                            <StatusBadge status={f.validation_status} />
                          </div>
                          <div className="mt-1 flex items-center justify-between gap-2 text-sm">
                            <span className="tabular-nums font-semibold text-slate-900">
                              {f.raw_value || "—"}
                              {f.normalized_value && f.normalized_value !== f.raw_value && (
                                <span className="ml-2 font-mono text-xs font-normal text-slate-500">
                                  ({f.normalized_value})
                                </span>
                              )}
                            </span>
                            <div
                              className="flex items-center gap-1"
                              onClick={(e) => e.stopPropagation()}
                            >
                              <button
                                type="button"
                                onClick={() =>
                                  reviewMut.mutate({ fieldId: f.id, action: "confirm" })
                                }
                                className="rounded p-1 text-emerald-700 hover:bg-emerald-50"
                                aria-label={`Confirm ${f.name}`}
                              >
                                <Check className="h-3.5 w-3.5" />
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  setEditingFieldId(f.id);
                                  setEditValue(f.normalized_value || "");
                                }}
                                className="rounded p-1 text-sky-700 hover:bg-sky-50"
                                aria-label={`Correct ${f.name}`}
                              >
                                <Edit3 className="h-3.5 w-3.5" />
                              </button>
                            </div>
                          </div>
                          {f.validation_messages.length > 0 && (
                            <p className="mt-1 text-xs text-rose-700">
                              {f.validation_messages.join(" ")}
                            </p>
                          )}
                          {isEditing && (
                            <div
                              className="mt-2 flex flex-wrap gap-2 border-t border-slate-200 pt-2"
                              onClick={(e) => e.stopPropagation()}
                            >
                              <input
                                type="text"
                                value={editValue}
                                onChange={(e) => setEditValue(e.target.value)}
                                placeholder="Normalized value"
                                className="w-36 rounded border border-slate-300 bg-white px-2 py-1 text-xs font-mono"
                              />
                              <input
                                type="text"
                                value={editReason}
                                onChange={(e) => setEditReason(e.target.value)}
                                placeholder="Reason for correction"
                                className="min-w-[140px] flex-1 rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                              />
                              <button
                                type="button"
                                onClick={() =>
                                  reviewMut.mutate({
                                    fieldId: f.id,
                                    action: "correct",
                                    value: editValue,
                                    reason: editReason || "Manual review correction",
                                  })
                                }
                                className="rounded bg-[#0f2544] px-2.5 py-1 text-xs font-medium text-white"
                              >
                                Save
                              </button>
                              <button
                                type="button"
                                onClick={() => setEditingFieldId(null)}
                                className="rounded border border-slate-300 px-2 py-1 text-xs text-slate-600"
                              >
                                Cancel
                              </button>
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>
      )}
    </div>
  );
}
