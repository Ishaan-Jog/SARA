import { Fragment, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { FileCog, MessageCircleQuestion } from "lucide-react";
import { api } from "../lib/api";
import { fmtDateTime, humanize } from "../lib/format";
import type { Complaint, Followup, FollowupReason } from "../lib/types";
import { Badge, Button, inputClass, useLoad } from "./ui";

export const FOLLOWUP_META: Record<Followup["status"], { label: string; tone: "info" | "warning" | "critical" | "success" }> = {
  waiting: { label: "Waiting for reply", tone: "info" },
  reminded: { label: "Reminded", tone: "warning" },
  escalated_human: { label: "Needs a person", tone: "critical" },
  answered: { label: "Answered", tone: "success" },
};
export const REASON_LABEL: Record<FollowupReason, string> = {
  missing_info: "Missing information",
  confirm_resolution: "Confirm the repair",
};

/** Extension 01 in the case view: policy version, questions still unanswered, answers, routing history. */
export function PolicyPanel({ complaint: c }: { complaint: Complaint }) {
  const history = useLoad(() => api.policyHistory(c.id), [c.id, c.policy_version]);
  const departments = useLoad(() => api.departments());
  const name = (id: number | null) => departments.data?.find((d) => d.id === id)?.name ?? (id ? `#${id}` : "—");
  const answers = Object.entries(c.answers ?? {});
  if (!c.policy_version && !history.data?.length) return null;
  return (
    <section className="rounded-[var(--radius-panel)] border border-line bg-white p-5">
      <h2 className="flex items-center gap-2 font-semibold"><FileCog className="size-4 text-muted" aria-hidden />Policy and extra questions</h2>
      <p className="mt-2 text-[0.95rem]">Rules applied: <span className="font-semibold">{c.policy_version ?? "V1 (baseline)"}</span></p>
      {(c.missing_fields?.length ?? 0) > 0
        ? <p className="mt-1 text-[0.95rem] text-warning">Still waiting for: {c.missing_fields!.map(humanize).join(", ")}. The citizen sees these questions on their complaint page.</p>
        : c.policy_version && <p className="mt-1 text-[0.95rem] text-success">All required details given.</p>}
      {answers.length > 0 && (
        <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-[0.95rem]">
          {answers.map(([k, v]) => <Fragment key={k}><dt className="text-muted">{humanize(k)}</dt><dd>{String(v)}</dd></Fragment>)}
        </dl>
      )}
      {history.data && history.data.length > 0 && (
        <ol className="mt-3 space-y-2 border-t border-line pt-3 text-sm">
          {history.data.map((h, i) => (
            <li key={i}>
              <p className="font-semibold">{h.policy_version}: {humanize(h.reason_code)}</p>
              <p className="text-muted">
                {h.previous_dept_id !== h.new_dept_id ? <>{name(h.previous_dept_id)} → {name(h.new_dept_id)}. </> : <>{name(h.new_dept_id)}. </>}
                Deadline {fmtDateTime(h.previous_deadline)} → {fmtDateTime(h.new_deadline)}, counted from the original submission.
              </p>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

/** Extension 05 in the case view: ask the citizen something, and see who has not replied. */
export function FollowupPanel({ complaint: c }: { complaint: Complaint }) {
  const list = useLoad(() => api.followups(c.id), [c.id]);
  const [reason, setReason] = useState<FollowupReason>(c.status === "Resolved" ? "confirm_resolution" : "missing_info");
  const [urgent, setUrgent] = useState(c.urgency >= 4);
  const [hours, setHours] = useState(24);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const open = (list.data ?? []).some((f) => f.status !== "answered");

  async function ask(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.createFollowup({ complaint_id: c.id, reason, urgent, wait_hours: hours });
      list.reload();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="rounded-[var(--radius-panel)] border border-line bg-white p-5">
      <h2 className="flex items-center gap-2 font-semibold"><MessageCircleQuestion className="size-4 text-muted" aria-hidden />Waiting for the citizen</h2>
      {list.data && list.data.length > 0 && (
        <ul className="mt-3 space-y-2 text-[0.95rem]">
          {list.data.map((f) => (
            <li key={f.id} className="flex flex-wrap items-center justify-between gap-2">
              <span>{REASON_LABEL[f.reason]}{f.urgent ? ", urgent" : ""}<span className="block text-sm text-muted">{f.reminder_count} of {f.urgent ? 1 : f.max_reminders} reminders, next {fmtDateTime(f.next_action_at)}</span></span>
              <Badge tone={FOLLOWUP_META[f.status].tone}>{FOLLOWUP_META[f.status].label}</Badge>
            </li>
          ))}
        </ul>
      )}
      {!open && !["Closed"].includes(c.status) && (
        <form onSubmit={ask} className="mt-3 space-y-2 border-t border-line pt-3 text-[0.95rem]">
          <label className="block">Ask the citizen
            <select className={`${inputClass} mt-1`} value={reason} onChange={(e) => setReason(e.target.value as FollowupReason)}>
              <option value="missing_info">For missing information</option>
              <option value="confirm_resolution">To confirm the repair</option>
            </select>
          </label>
          <label className="block">Remind after
            <select className={`${inputClass} mt-1`} value={hours} onChange={(e) => setHours(Number(e.target.value))}>
              <option value={0}>Now (for a demo)</option>
              <option value={24}>1 day</option>
              <option value={48}>2 days</option>
              <option value={72}>3 days</option>
            </select>
          </label>
          <label className="flex items-center gap-2"><input type="checkbox" className="size-4" checked={urgent} onChange={(e) => setUrgent(e.target.checked)} />Urgent: a person looks after one unanswered reminder</label>
          <Button type="submit" size="sm" busy={busy}>Send to the citizen</Button>
          {error && <p className="text-sm text-critical-dark">{error}</p>}
        </form>
      )}
      <p className="mt-3 text-sm text-muted">Silence never closes a case. <Link className="font-semibold text-primary hover:underline" to="/staff/followups">All follow-ups</Link></p>
    </section>
  );
}
