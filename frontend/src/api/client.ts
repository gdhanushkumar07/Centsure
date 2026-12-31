export const API_BASE =
  (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") ||
  "http://localhost:8000";

const TOKEN_STORAGE_KEY = "centsure_demo_token";

export function getStoredToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string | null): void {
  try {
    if (token) {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // ignore storage errors in private mode
  }
}

export class ApiClientError extends Error {
  status: number;
  code: string;
  traceId?: string;

  constructor(status: number, code: string, message: string, traceId?: string) {
    super(message);
    this.status = status;
    this.code = code;
    this.traceId = traceId;
  }
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(init.headers);
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(init.body instanceof FormData) && init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const resp = await fetch(`${API_BASE}/api/v1${path}`, { ...init, headers });
  if (resp.status === 204) {
    return undefined as T;
  }
  const text = await resp.text();
  const payload = text ? JSON.parse(text) : {};
  if (!resp.ok) {
    const err = payload?.error;
    throw new ApiClientError(
      resp.status,
      err?.code || "HTTP_ERROR",
      err?.message || `Request failed (${resp.status})`,
      err?.trace_id,
    );
  }
  return payload as T;
}

export interface Persona {
  persona_id: string;
  display_name: string;
  family_id: string;
  member_id: string | null;
  role: "head" | "member";
}

export interface LoginResponse {
  token: string;
  expires_at: number;
  persona_id: string;
  role: "head" | "member";
  display_name: string;
  member_id: string | null;
}

export interface MemberItem {
  id: string;
  display_name: string;
  relation: string;
  date_of_birth: string | null;
  is_resident: boolean | null;
}

export interface DocumentItem {
  id: string;
  member_id: string | null;
  original_name: string;
  sha256: string;
  doc_type: string;
  parser_name: string | null;
  parser_version: string | null;
  as_of_date: string | null;
  page_count: number | null;
  status: "uploaded" | "extracted" | "needs_review" | "ready" | "failed";
  status_message: string | null;
  created_at: string;
}

export interface ExtractedFieldItem {
  id: string;
  name: string;
  raw_value: string | null;
  normalized_value: string | null;
  value_type: string;
  page_no: number | null;
  bbox: number[] | null;
  validation_status: string;
  validation_messages: string[];
}

export interface ExtractedRecordItem {
  id: string;
  record_type: string;
  entity_key: string | null;
  member_id: string | null;
  fields: ExtractedFieldItem[];
}

export interface ConflictSide {
  field_id: string;
  raw_value: string | null;
  normalized_value: string | null;
  document_id: string | null;
  document_name: string | null;
  page_no: number | null;
  bbox: number[] | null;
}

export interface ConflictItem {
  id: string;
  entity_key: string;
  field_name: string;
  status: string;
  chosen_field_id: string | null;
  resolved_reason: string | null;
  resolved_at: string | null;
  side_a: ConflictSide | null;
  side_b: ConflictSide | null;
}

export interface RecordRow {
  account_id: string;
  kind: "fd" | "mf" | "bank";
  member_id: string;
  member_name: string | null;
  institution: string;
  masked_number: string;
  scheme_name?: string;
  amount_paise: number;
  rate_bps?: number | null;
  maturity_date?: string | null;
  as_of_date: string | null;
  source_document_id: string | null;
  source_record_id: string | null;
}

export interface OverviewResponse {
  total: { paise: number; display: string };
  allocation: { fd: string; mf: string; bank: string };
  totals_by_kind?: {
    fd: { paise: number; display: string };
    mf: { paise: number; display: string };
    bank: { paise: number; display: string };
  };
  document_counts: Record<string, number>;
  open_conflicts: number;
  holding_count: number;
  calculation_trace: { label: string; expression: string; value: string | null }[];
  scope_note: string;
}

export interface RequiredInputItem {
  key: string;
  label: string;
  type: string;
  options?: string[];
  why: string;
}

export interface CitationItem {
  citation_id: string;
  marker: string;
  kind: "field" | "chunk" | "rule" | "calculation" | "user_stated";
  source_id: string;
  document?: string | null;
  document_id?: string | null;
  page?: number | null;
  bbox?: number[] | null;
  label?: string;
  value?: string;
  rule_id?: string;
  section?: string | null;
  excerpt?: string;
}

export interface AnswerPayload {
  message_id: string;
  status: "VERIFIED" | "ESTIMATE" | "NEEDS_INPUT" | "CONFLICT" | "UNSUPPORTED";
  intent: string;
  headline: string;
  explanation: string;
  required_inputs: RequiredInputItem[];
  calculation: { label: string; value: string; citations: string[] }[];
  citations: CitationItem[];
  assumptions: string[];
  missing_information: string[];
  conflicts: Record<string, unknown>[];
  checks: { id: string; passed: boolean; detail?: string }[];
  degraded: boolean;
}

export interface SourceReceiptResponse {
  citation_id: string;
  marker: string;
  kind: string;
  source_id: string;
  snapshot: Record<string, unknown>;
}

export interface HealthResponse {
  status: string;
  db: { status: string; engine: string; foreign_keys?: boolean };
  rules: {
    status: string;
    verified: boolean;
    verified_rules?: number;
    total_rules?: number;
    tax_year?: string;
  };
  llm: {
    enabled: boolean;
    provider: string;
    model: string;
    api_key_configured: boolean;
    streaming: boolean;
  };
  public_demo: boolean;
}

export const api = {
  health: () => apiFetch<HealthResponse>("/health"),
  personas: () => apiFetch<{ personas: Persona[] }>("/demo/personas"),
  login: (persona_id: string) =>
    apiFetch<LoginResponse>("/demo/login", {
      method: "POST",
      body: JSON.stringify({ persona_id }),
    }),
  resetDemo: () => apiFetch<{ reset: boolean; seeded: Record<string, number> }>("/demo/reset", { method: "POST" }),
  members: () => apiFetch<{ members: MemberItem[] }>("/members"),
  getTaxProfile: (memberId: string, taxYear = "2026-27") =>
    apiFetch<{
      member_id: string;
      tax_year: string;
      profile: {
        regime: "new" | "old" | null;
        salary_gross_paise: number | null;
        pension_gross_paise: number | null;
        other_interest_paise: number | null;
        deductions_paise: number | null;
        has_special_rate_income: boolean;
        source: string;
        updated_at: string;
      } | null;
    }>(`/members/${memberId}/tax-profile?tax_year=${encodeURIComponent(taxYear)}`),
  putTaxProfile: (
    memberId: string,
    body: {
      tax_year: string;
      regime: "new" | "old" | null;
      salary_gross_paise: number | null;
      pension_gross_paise: number | null;
      other_interest_paise: number | null;
      deductions_paise: number | null;
      has_special_rate_income: boolean;
    },
  ) =>
    apiFetch(`/members/${memberId}/tax-profile`, {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  overview: (memberId?: string) =>
    apiFetch<OverviewResponse>(
      memberId ? `/overview?member_id=${encodeURIComponent(memberId)}` : "/overview",
    ),
  documents: () => apiFetch<{ documents: DocumentItem[] }>("/documents"),
  documentDetail: (id: string) =>
    apiFetch<{ document: DocumentItem; records: ExtractedRecordItem[] }>(`/documents/${id}`),
  uploadDocument: (file: File, memberId?: string) => {
    const form = new FormData();
    form.append("file", file);
    if (memberId) form.append("member_id", memberId);
    return apiFetch<{ document: DocumentItem; ingestion: Record<string, unknown> }>("/documents", {
      method: "POST",
      body: form,
    });
  },
  promoteDocument: (id: string) =>
    apiFetch<{ status: string; promoted: Record<string, number>; blocked_fields: { name: string; reason: string }[] }>(
      `/documents/${id}/promote`,
      { method: "POST" },
    ),
  deleteDocument: (id: string) =>
    apiFetch<void>(`/documents/${id}`, { method: "DELETE" }),
  reviewField: (fieldId: string, body: { action: "confirm" | "correct" | "reject"; value?: string; reason?: string }) =>
    apiFetch<{ field: ExtractedFieldItem; review_id: string }>(`/fields/${fieldId}/review`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  conflicts: (status?: string) =>
    apiFetch<{ conflicts: ConflictItem[] }>(
      status ? `/conflicts?status=${encodeURIComponent(status)}` : "/conflicts",
    ),
  resolveConflict: (id: string, body: { chosen_field_id?: string | null; reason: string }) =>
    apiFetch<{ id: string; status: string }>(`/conflicts/${id}/resolve`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  records: (params: { member_id?: string; kind?: string; q?: string } = {}) => {
    const qs = new URLSearchParams();
    if (params.member_id) qs.set("member_id", params.member_id);
    if (params.kind) qs.set("kind", params.kind);
    if (params.q) qs.set("q", params.q);
    const s = qs.toString();
    return apiFetch<{ records: RecordRow[] }>(`/records${s ? `?${s}` : ""}`);
  },
  createChatSession: () =>
    apiFetch<{ session_id: string; created_at: string }>("/chat/sessions", { method: "POST" }),
  askMessage: (sessionId: string, text: string, supplied: Record<string, unknown> = {}) =>
    apiFetch<AnswerPayload>(`/chat/sessions/${sessionId}/messages`, {
      method: "POST",
      body: JSON.stringify({ text, supplied }),
    }),
  getSource: (citationId: string) => apiFetch<SourceReceiptResponse>(`/sources/${citationId}`),
  evalRuns: () =>
    apiFetch<{
      runs: {
        id: string;
        system: string;
        split: string;
        git_commit: string | null;
        model: string | null;
        rules_version: string | null;
        started_at: string | null;
        finished_at: string | null;
        metrics: Record<string, unknown>;
      }[];
    }>("/eval/runs"),
};

export async function fetchDocumentBlobUrl(documentId: string): Promise<string> {
  const token = getStoredToken();
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const resp = await fetch(`${API_BASE}/api/v1/documents/${documentId}/file`, { headers });
  if (!resp.ok) {
    throw new Error(`Could not load PDF (${resp.status})`);
  }
  const blob = await resp.blob();
  return URL.createObjectURL(blob);
}
