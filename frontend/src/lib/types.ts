// Shapes mirror the SARA API (see /openapi.json and FRONTEND_BRIEF.md). Keep them in sync.

export type Role = "citizen" | "officer" | "admin";
export type ComplaintStatus = "Pending" | "Assigned" | "In Progress" | "Resolved" | "Reopened" | "Closed";
export type Queue = "ROUTINE" | "HUMAN_REVIEW" | "RESTRICTED_REVIEW";
export type Language = "english" | "marathi" | "hindi" | "mixed" | "unknown";

export interface ContactFields {
  name: string;
  phone: string;
  email: string | null;
}

export interface User {
  name: string | null;
  phone: string | null;
  email: string | null;
  preferred_language: import("./i18n").Lang;
  id: number;
  username: string;
  role: Role;
  department_id: number | null;
}

export interface Category {
  id: number;
  code: string;
  name: string;
  department_id: number;
  sla_hours: number;
}

export interface Department {
  id: number;
  name: string;
  sla_hours: number;
}

export interface Location {
  locality: string;
  taluka: string;
  pincode?: string | null;
}

export interface ComplaintCreate {
  title: string;
  description: string;
  ai_formatted_description?: string | null;
  category_code: string;
  location: Location;
  urgency: number;
  intake_confidence?: number | null;
  intake_sensitive_hint?: boolean;
}

export interface Complaint {
  citizen?: Pick<User, "id" | "name" | "phone">;
  id: number;
  registration_number?: string;
  title: string;
  description: string;
  location: Location;
  urgency: number;
  category_code: string | null;
  department: string;
  status: ComplaintStatus;
  created_at: string;
  sla_deadline: string | null;
  resolved_at: string | null;
  escalated_at: string | null;
  resolution_note: string | null;
  /** Extension 01: the policy version applied and the questions still unanswered. */
  policy_version?: string | null;
  missing_fields?: string[];
  answers?: Record<string, unknown>;
  ai_formatted_description?: string | null;
}

export interface Draft {
  language: Language;
  title: string | null;
  description: string | null;
  category_code: string | null;
  location: { locality: string | null; taluka: string | null; pincode: string | null };
  urgency: number | null;
}

export interface Preview {
  draft: Draft;
  missing_fields: string[];
  validation_errors: string[];
  ready_for_confirmation: boolean;
  payload: ComplaintCreate | null;
  report_id: string;
  requires_review: boolean;
  urgency_reasons?: string[];
}

export interface Transcription {
  text: string;
  languages: string[];
}

export interface AuditLog {
  id: number;
  action: string;
  actor: string;
  created_at: string;
}

export interface PolicyDecision {
  complaint_id: number;
  queue: Queue;
  reason_code: string;
  rule_text: string;
  mask_identity: boolean;
  external_ai_allowed: boolean;
  ai_may_propose_resolution: boolean;
  external_category_id: string | null;
  policy_version: string;
  decided_at: string;
}

export interface TraceInfo {
  trace_id?: string | null;
  public?: boolean;
  url?: string;
}

export interface RunResult {
  queue?: Queue;
  reason_code?: string;
  actions?: string[];
  case_memory?: Record<string, unknown>;
  duplicates?: Record<string, unknown>;
  sla?: { status?: string; risk?: number };
  recurrence?: { status?: string; matches?: number };
  trace?: TraceInfo;
}

export type RunStatus = "queued" | "running" | "completed" | "needs_review" | "retry_pending" | "failed";

export interface AgentRun {
  id?: number;
  run_id: string;
  complaint_id?: number;
  status: RunStatus;
  attempts: number;
  max_attempts?: number;
  last_error_code: string | null;
  result: RunResult | null;
  created_at?: string;
  updated_at: string;
}

export interface RecommendationStep {
  action: string;
  source_id: string;
  evidence_quote: string;
}

export interface Recommendation {
  status: "recommendation" | "insufficient_evidence" | "human_review_required";
  steps: RecommendationStep[];
  source_ids: string[];
  model: string | null;
  created_at: string;
}

export interface RiskFactors {
  T: number;
  D: number;
  H: number;
  B: number;
}

export interface Risk {
  score: number;
  level: "normal" | "watch" | "high";
  factors: RiskFactors;
  contributions: RiskFactors;
  elapsed_hours: number;
  remaining_hours: number;
  deadline_reached: boolean;
  overdue: boolean;
  department_samples?: number;
  category_samples?: number;
  warnings: string[];
  alert_reasons: string[];
  recommendation: string | null;
  requires_review: boolean;
}

export interface SlaAlert {
  complaint_id?: number;
  sla_deadline?: string;
  risk_score: number;
  risk_level: Risk["level"];
  alert_details: Risk;
  active: boolean;
  first_seen_at?: string;
  last_evaluated_at: string;
}

export interface SlaAssessment {
  complaint_id: number;
  department_id: number;
  external_category_id: string | null;
  status: ComplaintStatus;
  urgency: number;
  created_at: string;
  sla_deadline: string;
  active_reports: number;
  active_work_units: number;
  capacity: number;
  risk: Risk;
}

export interface AiAuditEvent {
  actor: string;
  agent: string;
  action: string;
  model: string | null;
  confidence: number | null;
  reason_code: string | null;
  reasoning: string | null;
  details: Record<string, unknown> | null;
  created_at: string;
}

export interface DuplicateProposal {
  id: number;
  incoming_id?: number;
  anchor_id: number;
  semantic_similarity: number;
  hours_apart?: number;
  duplicate_score: number;
  status: "pending" | "approved" | "rejected";
}

export interface Analysis {
  complaint_id: number;
  policy: PolicyDecision | null;
  agent_runs: AgentRun[];
  recommendations: Recommendation[];
  duplicate_proposals: DuplicateProposal[];
  sla_alerts: SlaAlert[];
  ai_audit: AiAuditEvent[];
  labels: string;
}

export interface ReviewItem {
  id: number;
  title: string;
  status: ComplaintStatus;
  urgency: number;
  created_at: string;
  sla_deadline: string | null;
  queue: Queue;
  reason_code: string;
  rule_text: string;
  mask_identity: boolean;
}

export interface DecisionResult {
  proposal_id: number;
  status: "approved" | "rejected";
  incident_id: number | null;
}

export interface Incident {
  id: number;
  root_complaint_id: number;
  created_at: string;
  members: { complaint_id: number; status: ComplaintStatus; urgency: number; sla_deadline: string | null; added_at: string }[];
}

export interface NotificationRow {
  id: number;
  complaint_id: number | null;
  channel: string;
  audience: string;
  template: string;
  payload: Record<string, unknown>;
  status: "pending" | "simulated" | "failed";
  created_at: string;
}

export interface WebhookRow {
  id: number;
  complaint_id: number | null;
  mock_webhook_id: string | null;
  event: string;
  payload: Record<string, unknown>;
  status: "pending" | "delivered" | "simulated" | "failed";
  attempts: number;
  last_error: string | null;
  created_at: string;
}

export interface SecurityEvent {
  id: number;
  created_at: string;
  source: string;
  severity: "low" | "medium" | "high";
  actor_id: number | null;
  complaint_id: number | null;
  action: string;
  decision: string;
  reason_code: string;
}

export interface ProcessResult {
  jobs: { job_id: number; complaint_id: number; status: RunStatus }[];
  delivery: Record<string, unknown>;
}

export type TaskStatus = "blocked" | "ready" | "in_progress" | "done" | "escalated";

export interface TaskTransfer {
  id: number;
  from_department_id: number;
  from_department_name?: string;
  to_department_id: number;
  to_department_name?: string;
  reason: string;
  transferred_by?: number | null;
  created_at: string;
}

export interface ComplaintTask {
  id: number;
  complaint_id: number;
  department_id: number;
  department_name?: string;
  title: string;
  owner_user_id: number | null;
  status: TaskStatus;
  required: boolean;
  deadline_at: string | null;
  can_start_now: boolean;
  blocked_by_task_ids: number[];
  loop_flagged: boolean;
  escalated_to_id: number | null;
  transfers: TaskTransfer[];
}

// Extension 04: field verification
export interface EvidencePhoto {
  id: number;
  complaint_id: number;
  kind: "before" | "after";
  uploader_role: string;
  created_at: string;
  width: number;
  height: number;
  taken_at: string | null;
  has_location: boolean;
  camera: string | null;
  image_url: string;
}

export interface EvidenceFinding {
  kind: "matched" | "suspicious" | "uncertain";
  code: string;
  text: string;
  evidence: Record<string, unknown>;
}

export type EvidenceVerdict = "plausible" | "needs_review" | "more_evidence";
export type EvidenceStatus = "not_required" | "pending" | "approved" | "rejected";

export interface EvidenceReview {
  id: number;
  complaint_id?: number;
  before_id?: number | null;
  after_id?: number;
  verdict: EvidenceVerdict;
  status: EvidenceStatus;
  findings?: { matched: EvidenceFinding[]; suspicious: EvidenceFinding[]; uncertain: EvidenceFinding[] };
  explanation?: { changed: string; consistent_with_category: "yes" | "no" | "unclear"; concerns: string[] } | null;
  explanation_model?: string | null;
  requested_by?: number;
  reviewer_id?: number | null;
  review_note?: string | null;
  decided_at: string | null;
  created_at: string;
}

export interface EvidenceBundle {
  photos: EvidencePhoto[];
  reviews: EvidenceReview[];
  label: string;
}

// extension 07: reopening & escalating missed deadlines
export type EscalationLevel = "duty_officer" | "supervisor" | "senior_officer" | "human_intervention";

export interface EscalationEvent {
  id: number;
  complaint_id: number;
  from_level: EscalationLevel;
  to_level: EscalationLevel;
  trigger_type: string;
  trigger_key: string;
  reason: string;
  triggered_by: string;
  previous_deadline: string | null;
  new_deadline: string | null;
  simulated_clock: string | null;
  created_at: string;
}

export interface EscalationTimeline {
  complaint_id: number;
  original_created_at: string;
  current_deadline: string | null;
  escalation_level: EscalationLevel;
  current_owner_role: string;
  reopen_count: number;
  human_intervention_required: boolean;
  escalations: EscalationEvent[];
}

// Extension 06: recurring hotspots
export type HotspotClass = "recurring" | "persistent_unrepaired" | "single_incident";

export interface HotspotReport {
  ref: string;
  source: "live" | "history";
  complaint_id: number | null;
  category: string;
  reported_on: string;
  repaired_on: string | null;
  status: string;
  pincode: string | null;
}

export interface HotspotIncident {
  number: number;
  category: string;
  category_name: string;
  first_reported: string;
  last_reported: string;
  repaired_on: string | null;
  report_count: number;
  after_repair: boolean;
  follows_incident: number | null;
  days_after_repair: number | null;
  note: string | null;
  reports: HotspotReport[];
}

export interface Hotspot {
  key: string;
  area: { taluka: string; locality: string; pincodes: string[] };
  group: string;
  classification: HotspotClass;
  categories: { code: string; name: string; incidents: number }[];
  departments: string[];
  incidents: HotspotIncident[];
  incident_count: number;
  report_count: number;
  returns_after_repair: number;
  median_days_to_return: number | null;
  first_reported: string;
  last_reported: string;
  explanation: string;
  hypothesis: { cause: string; inspection: string } | null;
  confidence: { score: number; level: "low" | "medium" | "high"; factors: string[] } | null;
  uncertainty: string[];
  cases: string[];
  inspection?: { id: number; status: InspectionStatus; proposed_at: string; reviewed_at: string | null } | null;
}

export interface HotspotList {
  as_of: string;
  lookback_days: number;
  same_incident_days: number;
  min_return_days: number;
  link_days: number;
  count: number;
  hotspots: Hotspot[];
}

export type InspectionStatus = "proposed" | "approved" | "rejected";

export interface Inspection {
  id: number;
  hotspot_key: string;
  taluka: string;
  locality: string;
  category_codes: string[];
  department_id: number | null;
  department_name: string | null;
  cause: string;
  inspection: string;
  confidence: number;
  confidence_level: "low" | "medium" | "high";
  evidence: { number: number; category: string; first_reported: string; repaired_on: string | null; after_repair: boolean; days_after_repair: number | null; cases: string[] }[];
  uncertainty: string[];
  status: InspectionStatus;
  as_of: string;
  proposed_at: string;
  reviewed_at: string | null;
  review_note: string | null;
}

export interface HotspotScan {
  recurring: number;
  proposed: number;
  refreshed: number;
  unchanged: number;
  below_threshold: number;
}

// Extension 05: saved drafts and follow-ups
export interface SavedDraft {
  id: string;
  status: "draft" | "submitted" | "discarded";
  payload: Record<string, unknown>;
  missing_fields: string[];
  complaint_id: number | null;
  created_at: string;
  updated_at: string;
}

export type FollowupReason = "missing_info" | "confirm_resolution";
export type FollowupStatus = "waiting" | "reminded" | "escalated_human" | "answered";

export interface Followup {
  id: number;
  complaint_id: number;
  reason: FollowupReason;
  status: FollowupStatus;
  reminder_count: number;
  max_reminders: number;
  urgent: boolean;
  next_action_at: string;
  last_notified_at: string | null;
  created_at: string;
  updated_at: string;
  complaint_status?: ComplaintStatus;
  title?: string;
  urgency?: number;
}

export interface FollowupScan {
  as_of: string;
  processed: number;
  reminded: number;
  flagged_human: number;
  details: { followup_id: number; complaint_id: number; action: "reminded" | "escalated_human"; reminder_number?: number; urgent?: boolean }[];
}

// Extension 01: live policy
export interface PolicyError { file: string; row: number; key: string; code: string; message: string }

export interface PolicyVersionRow {
  version: string;
  snapshot_hash: string;
  is_active: boolean;
  activated_by: number | null;
  activated_at: string;
  summary: { departments?: number; categories?: number; local_rules?: number; fields?: number };
}

export interface PolicyLogRow {
  id: number;
  version: string;
  outcome: "activated" | "noop_idempotent" | "rejected";
  actor_id: number | null;
  errors: PolicyError[];
  re_evaluated: number;
  created_at: string;
}

export interface PolicyActivation {
  version: string;
  status: "activated" | "noop_idempotent";
  re_evaluated: number;
  work_orders_queued: number;
  missing_field_cases: number;
}

export interface PolicyHistoryRow {
  policy_version: string;
  previous_dept_id: number | null;
  new_dept_id: number | null;
  previous_deadline: string | null;
  new_deadline: string | null;
  reason_code: string;
  missing_fields: string[];
  created_at: string;
}

export interface PolicyQuestion {
  field_id: string;
  prompt: string;
  field_type: "text" | "integer" | "boolean" | "enum";
  constraint_spec: string;
  choices?: string[];
  min?: number;
  max?: number;
  error?: string | null;
}

// Public CPGRAMS-style grievance status lookup (no auth required)
export interface PublicStatusTimelineItem {
  status: string;
  timestamp: string;
  remark?: string | null;
}

export interface PublicStatusResult {
  registration_number: string;
  status: ComplaintStatus;
  category: string | null;
  department: string | null;
  created_at: string;
  updated_at: string;
  timeline: PublicStatusTimelineItem[];
}

/** One place on the admin impact map: complaint counts only. */
export interface MapPlace {
  taluka: string;
  locality: string;
  total: number;
  open: number;
  live: number;
  history: number;
  categories: { name: string; count: number }[];
}
