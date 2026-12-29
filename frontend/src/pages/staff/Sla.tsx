import { useState } from "react";
import { Link } from "react-router-dom";
import { RefreshCw, Siren } from "lucide-react";
import { api } from "../../lib/api";
import { fmtDateTime } from "../../lib/format";
import { PageHeader } from "../../components/StaffLayout";
import { RiskBreakdown, riskLabel, riskTone } from "../../components/staff";
import { Badge, Button, Empty, ErrorNote, Panel, Spinner, useLoad } from "../../components/ui";

export function Sla() {
  const risks = useLoad(() => api.slaRisks());
  const alerts = useLoad(() => api.slaAlerts());
  const [busy, setBusy] = useState<"scan" | "escalate" | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<number | null>(null);

  async function run(kind: "scan" | "escalate") {
    setBusy(kind);
    setError(null);
    setMessage(null);
    try {
      const result = kind === "scan" ? await api.slaScan() : await api.escalateOverdue();
      setMessage(kind === "scan" ? `Scan finished: ${summarize(result)}` : `Escalation finished: ${summarize(result)}`);
      risks.reload();
      alerts.reload();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  return (
    <>
      <PageHeader
        title="SLA intelligence"
        description="Predicts which open cases may miss their deadline, before they do. Risk R = 0.4×time used + 0.3×department history + 0.2×category history + 0.1×backlog. Advisory only: it changes no complaint."
        actions={<>
          <Button variant="secondary" onClick={() => run("escalate")} busy={busy === "escalate"}><Siren className="size-4" aria-hidden />Escalate overdue</Button>
          <Button onClick={() => run("scan")} busy={busy === "scan"}><RefreshCw className="size-4" aria-hidden />Run scan</Button>
        </>}
      />
      {message && <p role="status" className="mb-4 rounded-md bg-success-soft px-4 py-2 text-success">{message}</p>}
      {error && <div className="mb-4"><ErrorNote message={error} /></div>}

      <div className="grid gap-6 xl:grid-cols-[1.5fr_1fr]">
        <Panel title="Open cases ranked by risk">
          {risks.loading && <Spinner label="Scoring…" />}
          {risks.error && <ErrorNote message={risks.error} onRetry={risks.reload} />}
          {risks.data && risks.data.length === 0 && <Empty title="No cases to score" body="Only active, unrestricted cases mapped to the official catalog are scored." />}
          <ul className="divide-y divide-line">
            {risks.data?.map((r) => (
              <li key={r.complaint_id} className="py-3">
                <button className="flex w-full flex-wrap items-center gap-3 text-left" aria-expanded={open === r.complaint_id} onClick={() => setOpen(open === r.complaint_id ? null : r.complaint_id)}>
                  <span className="w-14 font-semibold tabular-nums text-primary">#{r.complaint_id}</span>
                  <span className="w-12 font-bold tabular-nums">{r.risk.score.toFixed(2)}</span>
                  <Badge tone={riskTone[r.risk.level]}>{riskLabel[r.risk.level]}</Badge>
                  {r.risk.overdue && <Badge tone="critical">Deadline missed</Badge>}
                  <span className="text-sm text-muted">{r.external_category_id}, {r.status}, {r.risk.remaining_hours.toFixed(0)} h left, backlog {r.active_work_units}/{r.capacity}</span>
                </button>
                {open === r.complaint_id && (
                  <div className="mt-3 rounded-md bg-page p-4">
                    <RiskBreakdown risk={r.risk} />
                    <Link to={`/staff/grievances/${r.complaint_id}`} className="mt-3 inline-block font-semibold text-primary hover:underline">Open case</Link>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </Panel>

        <Panel title="Active alerts">
          {alerts.loading && <Spinner label="Loading…" />}
          {alerts.data && alerts.data.length === 0 && <p className="text-muted">No alerts. Run a scan to refresh.</p>}
          <ul className="space-y-3">
            {alerts.data?.map((a) => (
              <li key={`${a.complaint_id}-${a.sla_deadline}`} className="rounded-md border border-line p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <Link className="font-semibold text-primary hover:underline" to={`/staff/grievances/${a.complaint_id}`}>#{a.complaint_id}</Link>
                  <Badge tone={riskTone[a.risk_level]}>{riskLabel[a.risk_level]} {a.risk_score.toFixed(2)}</Badge>
                </div>
                {a.alert_details.alert_reasons.length > 0 && <p className="mt-1 text-sm">{a.alert_details.alert_reasons.map((x) => x.replace(/_/g, " ")).join(", ")}</p>}
                <p className="mt-1 text-sm text-muted">First seen {fmtDateTime(a.first_seen_at)}, checked {fmtDateTime(a.last_evaluated_at)}</p>
              </li>
            ))}
          </ul>
        </Panel>
      </div>
    </>
  );
}

function summarize(result: unknown): string {
  if (result && typeof result === "object") {
    return Object.entries(result as Record<string, unknown>)
      .filter(([, v]) => typeof v === "number" || (Array.isArray(v)))
      .map(([k, v]) => `${k.replace(/_/g, " ")} ${Array.isArray(v) ? v.length : v}`)
      .join(", ") || "done";
  }
  return "done";
}
