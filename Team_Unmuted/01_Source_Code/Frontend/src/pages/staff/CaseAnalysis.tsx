import { CitizenContact } from "../../components/CitizenContact";
import { useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Bot, MapPinned, CheckCircle2, Cog, Lock, ShieldAlert, ShieldCheck, User as UserIcon, XCircle } from "lucide-react";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { fmtDateTime, humanize, relativeDeadline } from "../../lib/format";
import type { Analysis, AuditLog, Complaint, ComplaintStatus } from "../../lib/types";
import { RiskBreakdown, TraceLink, runTone } from "../../components/staff";
import { TasksPanel } from "../../components/TasksPanel";
import { EscalationPanel } from "../../components/EscalationPanel";
import { EvidencePanel } from "../../components/Evidence";
import { FollowupPanel, PolicyPanel } from "../../components/CaseExtras";
import { DecisionReceipt } from "../../components/DecisionReceipt";
import { Badge, Button, ErrorNote, QueueBadge, Spinner, StatusBadge, inputClass, useLoad } from "../../components/ui";

const TRANSITIONS: Record<ComplaintStatus, ComplaintStatus[]> = {
  Pending: ["Assigned"], Assigned: ["In Progress"], "In Progress": ["Resolved"], Resolved: [], Reopened: ["In Progress"], Closed: [],
};

export function CaseAnalysis() {
  const id = Number(useParams().id);
  const data = useLoad(() => Promise.all([api.complaint(id), api.analysis(id), api.auditLogs(id)]), [id]);

  if (data.loading && !data.data) return <Spinner label="Loading case…" />;
  if (data.error) {
    return (
      <>
        <BackLink />
        <div className="mt-4"><ErrorNote message={data.error === "Complaint not found" ? "This case does not exist or is not visible to you. Restricted cases need clearance." : data.error} onRetry={data.reload} /></div>
      </>
    );
  }
  const [complaint, analysis, audit] = data.data!;
  return <CaseView complaint={complaint} analysis={analysis} audit={audit} onChange={data.reload} />;
}

function BackLink() {
  return <Link to="/staff/grievances" className="inline-flex items-center gap-1 font-medium text-primary hover:underline"><ArrowLeft className="size-4" aria-hidden />All grievances</Link>;
}

function CaseView({ complaint: c, analysis: a, audit, onChange }: { complaint: Complaint; analysis: Analysis; audit: AuditLog[]; onChange: () => void }) {
  const isAdmin = useAuth().user?.role === "admin";
  const p = a.policy;
  const latestRun = a.agent_runs[0];
  const rec = a.recommendations[0];
  const alert = a.sla_alerts[0];

  return (
    <>
      <BackLink />
      <div className="mt-4 flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="font-semibold tabular-nums text-muted">Grievance #{c.id}</p>
          <h1 className="text-2xl font-bold text-navy sm:text-[1.75rem]">{c.title}</h1>
          <p className="mt-1 text-muted">{c.department}, {c.category_code}, {relativeDeadline(c.sla_deadline)}</p><CitizenContact complaint={c} />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {p && <QueueBadge queue={p.queue} />}
          <StatusBadge status={c.status} />
        </div>
      </div>
      <p className="mt-3 rounded-md bg-sky px-3 py-2 text-sm text-primary">{a.labels}</p>
      <HotspotNote complaintId={c.id} />

      <div className="mt-6 grid gap-6 xl:grid-cols-[22rem_1fr]">
        <aside className="space-y-6">
          <section className="rounded-[var(--radius-panel)] border border-line bg-white p-5">
            <h2 className="flex items-center gap-2 font-semibold"><UserIcon className="size-4 text-muted" aria-hidden />Citizen's own words</h2>
            {p?.mask_identity && <p className="mt-2 flex items-center gap-1.5 text-sm text-critical-dark"><Lock className="size-3.5" aria-hidden />Identity protected</p>}
            <p className="mt-3 whitespace-pre-line">{c.description}</p>
            {c.ai_formatted_description && (
              <div className="mt-3 rounded-lg border border-blue-200 bg-sky/60 p-3">
                <p className="text-xs font-semibold uppercase tracking-wide text-primary">
                  AI-formatted summary (advisory)
                </p>
                <p className="mt-1 whitespace-pre-line text-sm">{c.ai_formatted_description}</p>
              </div>
            )}
            <dl className="mt-4 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 border-t border-line pt-3 text-[0.95rem]">
              <dt className="text-muted">Location</dt><dd>{[c.location.locality, c.location.taluka, c.location.pincode].filter(Boolean).join(", ")}</dd>
              <dt className="text-muted">Urgency</dt><dd>{c.urgency} of 5 (citizen)</dd>
              <dt className="text-muted">Submitted</dt><dd>{fmtDateTime(c.created_at)}</dd>
              <dt className="text-muted">Deadline</dt><dd>{fmtDateTime(c.sla_deadline)}</dd>
              {c.escalated_at && <><dt className="text-muted">Escalated</dt><dd>{fmtDateTime(c.escalated_at)}</dd></>}
            </dl>
          </section>
          <StatusActions complaint={c} onChange={onChange} />
          <PolicyPanel complaint={c} />
          <FollowupPanel complaint={c} />
        </aside>

        <ol className="space-y-4" aria-label="How SARA handled this case">
          <Step n={1} title="Policy gate" done={Boolean(p)}>
            {p ? (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center gap-2">
                  <QueueBadge queue={p.queue} />
                  <span className="font-medium">{humanize(p.reason_code)}</span>
                </div>
                <p className="border-l-2 border-saffron pl-3">{p.rule_text}</p>
                <ul className="grid gap-x-6 gap-y-1 text-[0.95rem] sm:grid-cols-2">
                  <Flag ok={!p.mask_identity} yes="Identity visible to staff" no="Identity hidden" />
                  <Flag ok={p.external_ai_allowed} yes="AI analysis allowed" no="Kept away from external AI" />
                  <Flag ok={p.ai_may_propose_resolution} yes="AI may propose a resolution" no="AI may not propose a resolution" />
                  <Flag ok={p.queue === "ROUTINE"} yes="No human review needed" no="Human review required" />
                </ul>
                <p className="text-sm text-muted">Category master {p.external_category_id ?? "not mapped"}, policy {p.policy_version}, decided {fmtDateTime(p.decided_at)}.</p>
              </div>
            ) : <p className="text-muted">No policy decision recorded.</p>}
          </Step>

          <Step n={2} title="Similar past cases" done={Boolean(rec)} skipped={p ? !p.external_ai_allowed : false}>
            {p && !p.external_ai_allowed ? (
              <p className="text-muted">Skipped on purpose: this case is not sent to external AI.</p>
            ) : rec ? (
              <div>
                <p className="text-sm text-muted">Supporting evidence from resolved historical cases, not a decision or a guaranteed outcome.{rec.model ? ` Written by ${rec.model}.` : ""}</p>
                {rec.steps.length === 0 ? <p className="mt-2">{humanize(rec.status)}: not enough similar resolved cases to suggest steps.</p> : (
                  <ol className="mt-3 space-y-3">
                    {rec.steps.map((s, i) => (
                      <li key={i} className="rounded-md border border-line p-3">
                        <p className="font-medium">{s.action}</p>
                        <p className="mt-1.5 text-sm text-muted">Why: case <span className="font-semibold text-ink">{s.source_id}</span> was resolved with “{s.evidence_quote}”</p>
                      </li>
                    ))}
                  </ol>
                )}
              </div>
            ) : <p className="text-muted">No recommendation yet. It appears after the agent run.</p>}
          </Step>

          <Step n={3} title="Possible duplicates" done={a.duplicate_proposals.length > 0}>
            {a.duplicate_proposals.length === 0 ? <p className="text-muted">No similar report in the same place within 72 hours.</p> : (
              <ul className="space-y-2">
                {a.duplicate_proposals.map((d) => (
                  <li key={d.id} className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-line px-3 py-2">
                    <span>Looks like <Link className="font-semibold text-primary hover:underline" to={`/staff/grievances/${d.anchor_id}`}>#{d.anchor_id}</Link>, score {d.duplicate_score.toFixed(2)}, text similarity {d.semantic_similarity.toFixed(2)}</span>
                    <Badge tone={d.status === "approved" ? "success" : d.status === "rejected" ? "neutral" : "warning"}>{humanize(d.status)}</Badge>
                  </li>
                ))}
                <li className="text-sm text-muted">Each report keeps its own number and tracking. Linking only groups them for officers.</li>
              </ul>
            )}
          </Step>

          <Step n={4} title="Deadline risk" done={Boolean(alert)}>
            {alert ? <RiskBreakdown risk={alert.alert_details} /> : <p className="text-muted">No SLA alert. Risk is predicted only for active, unrestricted cases on the official catalog.</p>}
          </Step>

          <Step n={5} title="Actions taken" done={Boolean(latestRun)}>
            {latestRun ? (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center gap-3">
                  <Badge tone={runTone[latestRun.status]}>{humanize(latestRun.status)}</Badge>
                  <span className="text-sm text-muted">Attempt {latestRun.attempts}, updated {fmtDateTime(latestRun.updated_at)}</span>
                  <TraceLink trace={latestRun.result?.trace} />
                </div>
                {latestRun.last_error_code && <p className="text-critical-dark">Error: {humanize(latestRun.last_error_code)}</p>}
                {latestRun.result?.actions?.length ? (
                  <ul className="flex flex-wrap gap-2">{latestRun.result.actions.map((x, i) => <li key={i}><Badge tone="info">{humanize(x)}</Badge></li>)}</ul>
                ) : null}
                <p className="text-sm text-muted">Work orders and notices are simulated in this prototype. See Notifications & actions.</p>
              </div>
            ) : <p className="text-muted">The agent has not processed this case yet.</p>}
          </Step>

          <Step n={6} title="Repair evidence" done={false}>
            <EvidencePanel complaintId={c.id} isAdmin={isAdmin} onChange={onChange} />
          </Step>

          <li>
            <TasksPanel complaintId={c.id} onTaskChange={onChange} />
            <EscalationPanel complaintId={c.id} onEscalated={onChange} />
          </li>
          <li>
            <DecisionReceipt complaintId={c.id} />
          </li>
          <li>
            <AuditTrail ai={a.ai_audit} human={audit} />
          </li>
        </ol>
      </div>
    </>
  );
}

function Step({ n, title, done, skipped, children }: { n: number; title: string; done: boolean; skipped?: boolean; children: ReactNode }) {
  return (
    <li className="relative rounded-[var(--radius-panel)] border border-line bg-white">
      <header className="flex items-center gap-3 border-b border-line px-5 py-3">
        <span className={`flex size-7 items-center justify-center rounded-full text-sm font-bold ${skipped ? "bg-page text-muted" : done ? "bg-navy text-white" : "bg-sky text-primary"}`}>{n}</span>
        <h2 className="text-lg font-semibold">{title}</h2>
      </header>
      <div className="px-5 py-4">{children}</div>
    </li>
  );
}

function Flag({ ok, yes, no }: { ok: boolean; yes: string; no: string }) {
  return (
    <li className="flex items-center gap-2">
      {ok ? <CheckCircle2 className="size-4 text-success" aria-hidden /> : <XCircle className="size-4 text-critical" aria-hidden />}
      {ok ? yes : no}
    </li>
  );
}

type ActorKind = "ai" | "rule" | "person";

function AuditTrail({ ai, human }: { ai: Analysis["ai_audit"]; human: AuditLog[] }) {
  const rows: { at: string; kind: ActorKind; who: string; what: string; extra: string }[] = [
    ...ai.map((e) => ({
      at: e.created_at, kind: "ai" as const, who: `${e.agent}${e.model ? ` (${e.model})` : ""}`, what: humanize(e.action),
      extra: [e.reason_code && humanize(e.reason_code), e.confidence !== null ? `confidence ${e.confidence.toFixed(2)}` : null, e.reasoning].filter(Boolean).join(". "),
    })),
    // The business log repeats each AI event as an AI_SYSTEM line; the AI audit above has the full record.
    ...human.filter((e) => e.actor !== "AI_SYSTEM").map((e) => ({
      at: e.created_at, kind: (e.actor.startsWith("SYSTEM") ? "rule" : "person") as ActorKind, who: e.actor, what: e.action, extra: "",
    })),
  ].sort((x, y) => Date.parse(x.at) - Date.parse(y.at));
  const icon = (k: ActorKind) =>
    k === "ai" ? <Bot className="size-4 text-teal" aria-label="AI system" />
      : k === "rule" ? <Cog className="size-4 text-muted" aria-label="System rule" />
      : <UserIcon className="size-4 text-primary" aria-label="Person" />;
  return (
    <section className="rounded-[var(--radius-panel)] border border-line bg-white">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-3">
        <h2 className="text-lg font-semibold">Audit trail</h2>
        <span className="flex flex-wrap gap-3 text-sm text-muted">
          <span className="inline-flex items-center gap-1"><Bot className="size-4 text-teal" aria-hidden />AI system</span>
          <span className="inline-flex items-center gap-1"><Cog className="size-4" aria-hidden />System rule</span>
          <span className="inline-flex items-center gap-1"><UserIcon className="size-4 text-primary" aria-hidden />Person</span>
        </span>
      </header>
      <ol className="divide-y divide-line">
        {rows.map((r, i) => (
          <li key={i} className="grid gap-1 px-5 py-2.5 sm:grid-cols-[8.5rem_1.5rem_1fr]">
            <span className="text-sm tabular-nums text-muted">{fmtDateTime(r.at)}</span>
            {icon(r.kind)}
            <span><span className="font-medium">{r.what}</span> <span className="text-muted">by {r.who}</span>{r.extra && <span className="block text-sm text-muted">{r.extra}</span>}</span>
          </li>
        ))}
        {rows.length === 0 && <li className="px-5 py-4 text-muted">No entries.</li>}
      </ol>
    </section>
  );
}

function StatusActions({ complaint: c, onChange }: { complaint: Complaint; onChange: () => void }) {
  const { user } = useAuth();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<ComplaintStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const next = TRANSITIONS[c.status];

  async function move(target: ComplaintStatus) {
    setBusy(target);
    setError(null);
    try {
      await api.updateStatus(c.id, target, target === "Resolved" ? note : undefined);
      onChange();
    } catch (err) {
      setError((err as Error).message === "Action unavailable" ? "Not allowed for your role. Restricted cases can only be updated by an administrator." : (err as Error).message);
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="rounded-[var(--radius-panel)] border border-line bg-white p-5">
      <h2 className="flex items-center gap-2 font-semibold"><ShieldCheck className="size-4 text-muted" aria-hidden />Update status</h2>
      {next.length === 0 ? (
        <p className="mt-2 text-muted">{c.status === "Resolved" ? "Waiting for the citizen to confirm or reopen. Only the citizen can close a case." : "No further status changes."}</p>
      ) : (
        <div className="mt-3 space-y-3">
          {next.includes("Resolved") && (
            <label className="block">
              <span className="text-sm font-medium">What was done (shown to the citizen)</span>
              <textarea className={`${inputClass} mt-1`} rows={3} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
            </label>
          )}
          <div className="flex flex-wrap gap-2">
            {next.map((s) => (
              <Button key={s} busy={busy === s} disabled={s === "Resolved" && !note.trim()} onClick={() => move(s)}>Mark {s.toLowerCase()}</Button>
            ))}
          </div>
          {user?.role === "officer" && <p className="flex items-center gap-1.5 text-sm text-muted"><ShieldAlert className="size-3.5" aria-hidden />AI never closes or rejects a case. Changes are recorded under your name.</p>}
        </div>
      )}
      {error && <div className="mt-3"><ErrorNote message={error} /></div>}
    </section>
  );
}

/** Extension 06: say so when this case is part of a problem that keeps coming back here. */
function HotspotNote({ complaintId }: { complaintId: number }) {
  const found = useLoad(() => api.complaintHotspot(complaintId), [complaintId]);
  const h = found.data?.hotspot;
  if (!h || h.classification === "single_incident") return null;
  const recurring = h.classification === "recurring";
  return (
    <p className={`mt-3 flex flex-wrap items-center gap-x-2 rounded-md px-3 py-2 text-sm ${recurring ? "bg-critical-soft text-critical-dark" : "bg-warning-soft text-warning"}`}>
      <MapPinned className="size-4 shrink-0" aria-hidden />
      <span>
        {recurring
          ? `This place is a recurring hotspot: ${h.incident_count} incidents, ${h.returns_after_repair} after earlier repairs.`
          : `This problem has repeated here ${h.incident_count} times without a repair in between.`}
      </span>
      <Link className="font-semibold underline" to={`/staff/hotspots?taluka=${encodeURIComponent(h.area.taluka)}&locality=${encodeURIComponent(h.area.locality)}`}>See the pattern</Link>
    </p>
  );
}
