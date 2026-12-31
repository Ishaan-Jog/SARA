import type {
  AgentRun,
  Analysis,
  AuditLog,
  Category,
  Complaint,
  ComplaintCreate,
  ComplaintStatus,
  ComplaintTask,
  DecisionResult,
  Department,
  DuplicateProposal,
  EscalationEvent,
  EscalationTimeline,
  EvidenceBundle,
  EvidencePhoto,
  EvidenceReview,
  Followup,
  FollowupReason,
  FollowupScan,
  Hotspot,
  HotspotList,
  HotspotScan,
  Incident,
  Inspection,
  InspectionStatus,
  NotificationRow,
  PolicyActivation,
  PolicyHistoryRow,
  PolicyLogRow,
  PolicyQuestion,
  PolicyVersionRow,
  Preview,
  ProcessResult,
  PublicStatusResult,
  ReviewItem,
  SavedDraft,
  SecurityEvent,
  SlaAlert,
  SlaAssessment,
  TaskStatus,
  Transcription,
  User,
  ContactFields,
  WebhookRow, MapPlace } from "./types";

const BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") || "http://127.0.0.1:8000";
const TOKEN_KEY = "sara.token";

/** An API failure with the server's own message (FastAPI `detail`). */
export class ApiError extends Error {
  constructor(public status: number, message: string, public body: unknown = null) {
    super(message);
  }
}

let token: string | null = sessionStorage.getItem(TOKEN_KEY);
let onUnauthorized: () => void = () => {};

export function setToken(value: string | null) {
  token = value;
  if (value) sessionStorage.setItem(TOKEN_KEY, value);
  else sessionStorage.removeItem(TOKEN_KEY);
}
export const getToken = () => token;
export function setUnauthorizedHandler(handler: () => void) {
  onUnauthorized = handler;
}

function messageFrom(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (detail && typeof detail === "object" && typeof (detail as { message?: unknown }).message === "string")
    return (detail as { message: string }).message;
  if (Array.isArray(detail)) return "Please check the highlighted fields.";
  if (status === 0) return "Cannot reach SARA. Check that the API is running.";
  if (status >= 500) return "SARA is having trouble right now. Please try again.";
  return `Request failed (${status}).`;
}

async function request<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  let body = init.body;
  if (init.json !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(init.json);
  }
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, { ...init, headers, body });
  } catch {
    throw new ApiError(0, messageFrom(0, null));
  }
  const text = await response.text();
  const data = text ? safeJson(text) : null;
  if (!response.ok) {
    if (response.status === 401 && token) {
      setToken(null);
      onUnauthorized();
    }
    throw new ApiError(response.status, messageFrom(response.status, data), data);
  }
  return data as T;
}

function safeJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return { detail: text };
  }
}

async function requestPublic<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers = new Headers(init.headers);
  let body = init.body;
  if (init.json !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(init.json);
  }
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, { ...init, headers, body });
  } catch {
    throw new ApiError(0, messageFrom(0, null));
  }
  const text = await response.text();
  const data = text ? safeJson(text) : null;
  if (!response.ok) {
    throw new ApiError(response.status, messageFrom(response.status, data), data);
  }
  return data as T;
}

const q = (params: Record<string, string | number | boolean | undefined | null>) => {
  const search = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") search.set(k, String(v));
  const s = search.toString();
  return s ? `?${s}` : "";
};

export const api = {
  // auth
  login: (username: string, password: string) =>
    request<{ access_token: string }>("/auth/login", { method: "POST", json: { username, password } }),
  register: (username: string, password: string, preferred_language: User["preferred_language"], contact: ContactFields) =>
    request<User>("/auth/register", { method: "POST", json: { username, password, preferred_language, ...contact } }),
  updateProfile: (data: ContactFields & { username: string }) =>
    request<User>("/auth/me", { method: "PATCH", json: data }),
  updateLanguage: (preferred_language: User["preferred_language"]) =>
    request<User>("/auth/me", { method: "PATCH", json: { preferred_language } }),
  transcribeFields: (fields: Partial<Record<"title" | "locality" | "taluka", string>>) =>
    request<Record<"title" | "locality" | "taluka", string | null>>("/intake/transcribe-fields", { method: "POST", json: fields }),
  me: () => request<User>("/auth/me"),

  // catalog
  categories: () => request<Category[]>("/categories"),
  departments: () => request<Department[]>("/departments"),

  // public status lookup (no auth required)
  publicStatus: (registration_number: string, recaptcha_token: string) =>
    requestPublic<PublicStatusResult>("/api/public/status", {
      method: "POST",
      json: { registration_number, recaptcha_token },
    }),

  // intake
  extract: (text: string, latest?: string) =>
    request<Preview>("/intake/extract", { method: "POST", json: latest && latest !== text ? { text, latest } : { text } }),
  confirm: (report_id: string, payload: ComplaintCreate) =>
    request<Complaint>("/intake/confirm", { method: "POST", json: { report_id, confirmed: true, payload } }),
  transcribe: (audio: Blob, language?: "en" | "hi" | "mr") => {
    const form = new FormData();
    if (language) form.append("language", language);
    const type = audio.type.split(";")[0];
    const ext = type.includes("mp4") ? "mp4" : type.includes("wav") ? "wav" : "webm";
    form.append("audio", audio, `recording.${ext}`);
    return request<Transcription>("/intake/transcribe", { method: "POST", body: form });
  },

  /** MP3 of one of SARA's short messages (fallback when the browser has no voice). */
  speak: async (text: string, language: "en" | "hi" | "mr") => {
    const headers = new Headers({ "Content-Type": "application/json" });
    if (token) headers.set("Authorization", `Bearer ${token}`);
    let response: Response;
    try {
      response = await fetch(`${BASE}/intake/speak`, { method: "POST", headers, body: JSON.stringify({ text, language }) });
    } catch {
      throw new ApiError(0, messageFrom(0, null));
    }
    if (!response.ok) throw new ApiError(response.status, messageFrom(response.status, safeJson(await response.text())));
    return response.blob();
  },

  // complaints
  complaints: (params: { status?: ComplaintStatus; skip?: number; limit?: number } = {}) =>
    request<Complaint[]>(`/complaints${q({ limit: 100, ...params })}`),
  /** Every visible complaint, fetched 100 at a time (the API's page limit). */
  allComplaints: async (max = 2000) => {
    const out: Complaint[] = [];
    for (let skip = 0; skip < max; skip += 100) {
      const page = await request<Complaint[]>(`/complaints${q({ skip, limit: 100 })}`);
      out.push(...page);
      if (page.length < 100) break;
    }
    return out;
  },
  complaint: (id: number) => request<Complaint>(`/complaints/${id}`),
  confirmResolution: (id: number) => request<Complaint>(`/complaints/${id}/confirm-resolution`, { method: "POST" }),
  reopen: (id: number) => request<Complaint>(`/complaints/${id}/reopen`, { method: "POST" }),
  updateStatus: (id: number, status: ComplaintStatus, resolution_note?: string) =>
    request<Complaint>(`/complaints/${id}/status`, { method: "PATCH", json: { status, resolution_note: resolution_note || null } }),
  auditLogs: (id: number) => request<AuditLog[]>(`/complaints/${id}/audit-logs`),
  // AI decision receipt: built from stored agent outputs and audit records only.
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  receipt: (id: number) => request<Record<string, any>>(`/complaints/${id}/receipt`),
  analysis: (id: number) => request<Analysis>(`/complaints/${id}/analysis`),
  escalateOverdue: () => request<unknown>("/complaints/escalate-overdue", { method: "POST" }),

  // staff
  reviewQueue: (queue: "HUMAN_REVIEW" | "RESTRICTED_REVIEW") => request<ReviewItem[]>(`/review-queue${q({ queue })}`),
  slaRisks: () => request<SlaAssessment[]>("/sla/risks"),
  slaScan: () => request<Record<string, unknown>>("/sla/scan", { method: "POST" }),
  slaAlerts: (active_only = true) => request<SlaAlert[]>(`/sla/alerts${q({ active_only })}`),
  proposals: () => request<DuplicateProposal[]>("/duplicates/proposals"),
  propose: (id: number) => request<DuplicateProposal[]>(`/duplicates/${id}/propose`, { method: "POST" }),
  decide: (proposalId: number, decision: "approve" | "reject", note: string) =>
    request<DecisionResult>(`/duplicates/proposals/${proposalId}/decision`, { method: "POST", json: { decision, note } }),
  incident: (id: number) => request<Incident>(`/duplicates/incidents/${id}`),
  agentRuns: (status?: string) => request<AgentRun[]>(`/agent-runs${q({ status, limit: 100 })}`),
  processRuns: () => request<ProcessResult>("/agent-runs/process?limit=10", { method: "POST" }),
  notifications: () => request<NotificationRow[]>("/outbox/notifications"),
  webhooks: () => request<WebhookRow[]>("/outbox/webhooks"),
  // field verification (Extension 04)
  evidence: (complaintId: number) => request<EvidenceBundle>(`/complaints/${complaintId}/evidence`),
  uploadEvidence: (complaintId: number, kind: "before" | "after", file: File) => {
    const form = new FormData();
    form.append("kind", kind);
    form.append("photo", file);
    return request<EvidencePhoto>(`/complaints/${complaintId}/evidence`, { method: "POST", body: form });
  },
  assessEvidence: (complaintId: number) => request<EvidenceReview>(`/complaints/${complaintId}/evidence/assess`, { method: "POST" }),
  evidenceReviews: (status = "pending") => request<EvidenceReview[]>(`/evidence-reviews${q({ status })}`),
  decideEvidence: (reviewId: number, decision: "approve" | "reject", note: string) =>
    request<{ id: number; status: string }>(`/evidence-reviews/${reviewId}/decision`, { method: "POST", json: { decision, note } }),
  /** Photos need the bearer token, so they are fetched as blobs, not plain <img src>. */
  evidenceImage: async (path: string) => {
    const response = await fetch(`${BASE}${path}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
    if (!response.ok) throw new ApiError(response.status, "Photo unavailable");
    return URL.createObjectURL(await response.blob());
  },
  securityEvents: (severity?: string) => request<SecurityEvent[]>(`/security/events${q({ severity, limit: 100 })}`),

  // extension 03: department tasks & dependencies
  delegatedCases: () => request<number[]>("/tasks/delegated"),
  tasks: (complaintId: number) =>
    request<{ tasks: ComplaintTask[]; can_create: boolean; editable: number[] }>(
      `/complaints/${complaintId}/tasks?with_permissions=true`
    ),
  createTask: (
    complaintId: number,
    payload: {
      department_id: number;
      title: string;
      deadline_at?: string | null;
      required?: boolean;
      depends_on_task_ids?: number[];
    },
  ) => request<ComplaintTask>(`/complaints/${complaintId}/tasks`, { method: "POST", json: payload }),
  updateTaskStatus: (taskId: number, status: TaskStatus) =>
    request<ComplaintTask>(`/tasks/${taskId}/status`, { method: "PATCH", json: { status } }),
  transferTask: (taskId: number, to_department_id: number, reason: string) =>
    request<ComplaintTask>(`/tasks/${taskId}/transfer`, { method: "POST", json: { to_department_id, reason } }),

  // extension 05: drafts, retried submission and follow-ups
  drafts: () => request<{ drafts: SavedDraft[] }>("/drafts").then((r) => r.drafts),
  draft: (id: string) => request<SavedDraft>(`/drafts/${id}`),
  createDraft: (id: string, payload: Record<string, unknown>) =>
    request<SavedDraft>("/drafts", { method: "POST", json: { draft_id: id, payload } }),
  updateDraft: (id: string, payload: Record<string, unknown>) =>
    request<SavedDraft>(`/drafts/${id}`, { method: "PATCH", json: { payload } }),
  discardDraft: (id: string) => request<{ id: string; status: string }>(`/drafts/${id}/discard`, { method: "POST" }),
  submitDraft: (id: string, idempotencyKey: string) =>
    request<Complaint>(`/drafts/${id}/submit`, { method: "POST", headers: { "Idempotency-Key": idempotencyKey } }),
  myFollowups: () => request<{ followups: Followup[] }>("/followups/mine").then((r) => r.followups),
  replyFollowup: (complaintId: number, message: string) =>
    request<{ closed_followups: number }>(`/followups/${complaintId}/answered`, { method: "POST", json: { message } }),
  followups: (complaintId?: number) => request<{ followups: Followup[] }>(`/followups${q({ complaint_id: complaintId })}`).then((r) => r.followups),
  createFollowup: (payload: { complaint_id: number; reason: FollowupReason; urgent: boolean; wait_hours: number; max_reminders?: number }) =>
    request<Followup>("/followups", { method: "POST", json: payload }),
  scanFollowups: (as_of?: string) => request<FollowupScan>("/followups/scan", { method: "POST", json: { as_of: as_of || undefined } }),

  // extension 01: live policy
  activePolicy: () => request<{ version: string; summary: PolicyVersionRow["summary"]; activated_at?: string }>("/policy/active"),
  policyVersions: () => request<{ versions: PolicyVersionRow[]; log: PolicyLogRow[] }>("/policy/versions"),
  checkPolicy: (version: string, files: Record<string, File>, activate: boolean) => {
    const form = new FormData();
    for (const [field, file] of Object.entries(files)) form.append(field, file);
    return request<PolicyActivation & { valid?: boolean; counts?: PolicyVersionRow["summary"] }>(
      `/policy/versions/${encodeURIComponent(version)}/${activate ? "activate" : "validate"}`, { method: "POST", body: form });
  },
  policyHistory: (complaintId: number) =>
    request<{ history: PolicyHistoryRow[] }>(`/complaints/${complaintId}/policy-history`).then((r) => r.history),
  questions: (complaintId: number) =>
    request<{ policy_version: string | null; questions: PolicyQuestion[]; answers: Record<string, unknown> }>(`/complaints/${complaintId}/questions`),
  saveAnswers: (complaintId: number, answers: Record<string, unknown>) =>
    request<{ ready: boolean; missing_fields: string[]; invalid_fields: Record<string, string> }>(
      `/complaints/${complaintId}/answers`, { method: "PATCH", json: { answers } }),

  // extension 07: reopening & escalating missed deadlines
  escalationTimeline: (complaintId: number) =>
    request<EscalationTimeline>(`/escalations/${complaintId}/timeline`),
  sweepEscalations: (payload: { as_of?: string; complaint_id?: number }) =>
    request<{ escalated_count: number; escalations: EscalationEvent[] }>("/escalations/sweep", { method: "POST", json: payload })
      .then((r) => r.escalations),
  // extension 06: recurring hotspots
  // Admin impact map: every complaint counted per place (counts only, no personal data).
  mapPoints: (include_history = true) => request<{ places: MapPlace[]; total: number }>(`/hotspots/map-points?include_history=${include_history}`),
  hotspots: (params: { lookback_days?: number; include_single?: boolean; include_unrepaired?: boolean; include_history?: boolean; as_of?: string; taluka?: string; locality?: string }) =>
    request<HotspotList>(`/hotspots${q(params)}`),
  complaintHotspot: (complaintId: number) =>
    request<{ classification: Hotspot["classification"] | "none"; hotspot: Hotspot | null }>(`/complaints/${complaintId}/hotspot`),
  scanHotspots: (as_of?: string, lookback_days?: number) =>
    request<HotspotScan>("/hotspots/scan", { method: "POST", json: { as_of: as_of || undefined, lookback_days } }),
  inspections: (status: InspectionStatus | "" = "proposed") => request<Inspection[]>(`/hotspots/inspections${q({ status })}`),
  decideInspection: (id: number, decision: "approve" | "reject", note: string) =>
    request<{ id: number; status: InspectionStatus }>(`/hotspots/inspections/${id}/decision`, { method: "POST", json: { decision, note } }),
};
