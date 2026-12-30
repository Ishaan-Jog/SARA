import { useState } from "react";
import { AlertOctagon, Clock, History, ShieldAlert } from "lucide-react";
import { api } from "../lib/api";
import { fmtDateTime, humanize } from "../lib/format";
import type { EscalationLevel } from "../lib/types";
import { Badge, Button, ErrorNote, Spinner, inputClass, useLoad } from "./ui";

const LEVEL_TONE: Record<EscalationLevel, "neutral" | "info" | "warning" | "critical"> = {
  duty_officer: "neutral",
  supervisor: "info",
  senior_officer: "warning",
  human_intervention: "critical",
};

export function EscalationPanel({
  complaintId,
  onEscalated,
}: {
  complaintId: number;
  onEscalated?: () => void;
}) {
  const loaded = useLoad(() => api.escalationTimeline(complaintId), [complaintId]);
  const [asOf, setAsOf] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  if (loaded.loading) {
    return (
      <section className="rounded-[var(--radius-panel)] border border-line bg-white p-5">
        <Spinner label="Loading escalation timeline…" />
      </section>
    );
  }
  if (loaded.error) {
    return (
      <section className="rounded-[var(--radius-panel)] border border-line bg-white p-5">
        <ErrorNote message={loaded.error} onRetry={loaded.reload} />
      </section>
    );
  }

  const tl = loaded.data!;

  async function runSweep(overrideIso?: string) {
    setBusy(true);
    setActionError(null);
    setActionMsg(null);
    try {
      const target = overrideIso || (asOf ? new Date(asOf).toISOString() : undefined);
      const swept = await api.sweepEscalations({
        complaint_id: complaintId,
        as_of: target,
      });
      if (swept.length === 0) {
        setActionMsg("No new escalations triggered (deadline not missed or already escalated).");
      } else {
        setActionMsg(`Escalated to ${humanize(swept[swept.length - 1].to_level)}.`);
      }
      loaded.reload();
      onEscalated?.();
    } catch (err) {
      setActionError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function simulatePastDeadline() {
    if (!tl.current_deadline) return;
    const past = new Date(new Date(tl.current_deadline).getTime() + 60_000).toISOString();
    setAsOf(past.slice(0, 16));
    void runSweep(past);
  }

  return (
    <section className="rounded-[var(--radius-panel)] border border-line bg-white p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <History className="size-4 text-muted" aria-hidden />
          <h3 className="text-base font-semibold">Escalation &amp; Reopen Timeline</h3>
          <Badge tone={LEVEL_TONE[tl.escalation_level] ?? "neutral"}>
            {humanize(tl.escalation_level)}
          </Badge>
        </div>
        <span className="text-xs text-muted">
          ID #{tl.complaint_id} · Reopened {tl.reopen_count}× · Owner: {humanize(tl.current_owner_role)}
        </span>
      </div>

      {tl.human_intervention_required && (
        <div className="mt-3 flex items-start gap-2 rounded-md border border-critical/30 bg-critical/5 px-3 py-2 text-sm text-critical-dark">
          <AlertOctagon className="mt-0.5 size-4 shrink-0" aria-hidden />
          <span>
            <strong>Human intervention required:</strong> Senior officer missed the SLA deadline.
            This grievance stays linked to ID #{tl.complaint_id} and requires manual leadership action.
          </span>
        </div>
      )}

      <dl className="mt-4 grid gap-3 text-sm sm:grid-cols-2">
        <div className="rounded-md bg-canvas px-3 py-2">
          <dt className="text-xs text-muted">Original submission</dt>
          <dd className="font-medium">{fmtDateTime(tl.original_created_at)}</dd>
        </div>
        <div className="rounded-md bg-canvas px-3 py-2">
          <dt className="text-xs text-muted">Current SLA deadline</dt>
          <dd className="font-medium">
            {tl.current_deadline ? fmtDateTime(tl.current_deadline) : "No active deadline"}
          </dd>
        </div>
      </dl>

      {/* Simulated clock controls for demo / SLA sweep */}
      <div className="mt-4 rounded-md border border-dashed border-line bg-canvas/50 p-3">
        <div className="flex flex-wrap items-center gap-2 text-xs font-medium text-muted">
          <Clock className="size-3.5" aria-hidden />
          <span>SLA Sweep (Simulated Clock)</span>
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <input
            type="datetime-local"
            value={asOf}
            onChange={(e) => setAsOf(e.target.value)}
            className={`${inputClass} max-w-[230px] text-xs`}
            aria-label="Simulated timestamp"
          />
          <Button size="sm" variant="secondary" busy={busy} onClick={() => void runSweep()}>
            Run sweep
          </Button>
          {tl.current_deadline && !tl.human_intervention_required && (
            <Button size="sm" variant="secondary" busy={busy} onClick={simulatePastDeadline}>
              <ShieldAlert className="size-3.5" aria-hidden />
              Simulate missed deadline
            </Button>
          )}
        </div>
        {actionMsg && <p className="mt-2 text-xs text-success">{actionMsg}</p>}
        {actionError && <p className="mt-2 text-xs text-critical-dark">{actionError}</p>}
      </div>

      {/* Unified timeline events */}
      {tl.escalations.length === 0 ? (
        <p className="mt-4 text-sm text-muted">No reopen or escalation events recorded yet.</p>
      ) : (
        <ol className="mt-4 space-y-3 border-l border-line pl-4">
          {tl.escalations.map((ev) => (
            <li key={ev.id} className="relative text-sm">
              <span className="absolute -left-[21px] top-1.5 size-2.5 rounded-full bg-primary" />
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={LEVEL_TONE[ev.to_level] ?? "neutral"}>
                  {humanize(ev.from_level)} → {humanize(ev.to_level)}
                </Badge>
                <span className="text-xs text-muted">{humanize(ev.trigger_type)}</span>
                <span className="text-xs text-muted">· {fmtDateTime(ev.created_at)}</span>
              </div>
              <p className="mt-1 text-foreground">{ev.reason}</p>
              <p className="text-xs text-muted">
                Deadline {ev.previous_deadline ? fmtDateTime(ev.previous_deadline) : "none"} → {ev.new_deadline ? fmtDateTime(ev.new_deadline) : "a person takes over"}
                {ev.simulated_clock ? " (simulated clock)" : ""}. By {ev.triggered_by}.
              </p>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
