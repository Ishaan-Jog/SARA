import { useState } from "react";
import { api } from "../../lib/api";
import { fmtDateTime, humanize } from "../../lib/format";
import { PageHeader } from "../../components/StaffLayout";
import { Table } from "../../components/staff";
import { Badge, ErrorNote, Spinner, useLoad } from "../../components/ui";

const tone = { low: "neutral", medium: "warning", high: "critical" } as const;

export function Security() {
  const [severity, setSeverity] = useState("");
  const events = useLoad(() => api.securityEvents(severity || undefined), [severity]);
  return (
    <>
      <PageHeader title="Security events" description="Signals from the input guard, such as prompt-injection attempts, role claims and blocked tool calls. Events hold codes only, never what the person typed. A quote can trigger the same signal, so treat these as indicators, not proof." />
      <div className="mb-3 flex items-center gap-3">
        <label htmlFor="sev" className="text-sm text-muted">Severity</label>
        <select id="sev" className="rounded-md border border-line bg-white px-2 py-1.5" value={severity} onChange={(e) => setSeverity(e.target.value)}>
          <option value="">All</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option>
        </select>
      </div>
      {events.loading && <Spinner label="Loading…" />}
      {events.error && <ErrorNote message={events.error} onRetry={events.reload} />}
      {events.data && (
        <Table head={["When", "Severity", "Signal", "Source", "Action", "Decision", "Account", "Complaint"]} empty={events.data.length === 0}>
          {events.data.map((e) => (
            <tr key={e.id}>
              <td className="px-4 py-3 text-sm text-muted">{fmtDateTime(e.created_at)}</td>
              <td className="px-4 py-3"><Badge tone={tone[e.severity]}>{humanize(e.severity)}</Badge></td>
              <td className="px-4 py-3 font-medium">{humanize(e.reason_code)}</td>
              <td className="px-4 py-3 text-sm">{humanize(e.source)}</td>
              <td className="px-4 py-3 text-sm">{humanize(e.action)}</td>
              <td className="px-4 py-3 text-sm">{humanize(e.decision)}</td>
              <td className="px-4 py-3 tabular-nums">{e.actor_id ?? "—"}</td>
              <td className="px-4 py-3 tabular-nums">{e.complaint_id ?? "—"}</td>
            </tr>
          ))}
        </Table>
      )}
    </>
  );
}
