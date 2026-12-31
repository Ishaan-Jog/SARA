import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../lib/api";
import { fmtDateTime, humanize } from "../../lib/format";
import { PageHeader } from "../../components/StaffLayout";
import { Table } from "../../components/staff";
import { Badge, ErrorNote, Spinner, useLoad } from "../../components/ui";

const tone = { pending: "neutral", simulated: "info", delivered: "success", failed: "critical" } as const;
const label = { pending: "Queued", simulated: "Simulated", delivered: "Delivered", failed: "Failed" } as const;

export function Outbox() {
  const [tab, setTab] = useState<"notices" | "orders">("notices");
  const notices = useLoad(() => api.notifications());
  const hooks = useLoad(() => api.webhooks());

  return (
    <>
      <PageHeader title="Notifications & actions" description="What SARA queued for citizens, departments and review teams. In this prototype, notices are simulated and work orders go only to a local mock endpoint. No real person or office is contacted." />
      <div role="tablist" className="mb-4 flex gap-2">
        {([["notices", "Notices"], ["orders", "Work orders & escalations"]] as const).map(([k, l]) => (
          <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
            className={`rounded-full border px-4 py-1.5 font-medium ${tab === k ? "border-navy bg-navy text-white" : "border-line bg-white hover:border-primary"}`}>{l}</button>
        ))}
      </div>

      {tab === "notices" && (
        <>
          {notices.loading && <Spinner label="Loading…" />}
          {notices.error && <ErrorNote message={notices.error} onRetry={notices.reload} />}
          {notices.data && (
            <Table head={["When", "Complaint", "To", "Channel", "Message", "Status"]} empty={notices.data.length === 0}>
              {notices.data.map((n) => (
                <tr key={n.id}>
                  <td className="px-4 py-3 text-sm text-muted">{fmtDateTime(n.created_at)}</td>
                  <td className="px-4 py-3">{n.complaint_id ? <Link className="font-semibold text-primary hover:underline" to={`/staff/grievances/${n.complaint_id}`}>#{n.complaint_id}</Link> : "—"}</td>
                  <td className="px-4 py-3">{humanize(n.audience)}</td>
                  <td className="px-4 py-3">{humanize(n.channel)}</td>
                  <td className="px-4 py-3">{humanize(n.template)}</td>
                  <td className="px-4 py-3"><Badge tone={tone[n.status]}>{label[n.status]}</Badge></td>
                </tr>
              ))}
            </Table>
          )}
        </>
      )}

      {tab === "orders" && (
        <>
          {hooks.loading && <Spinner label="Loading…" />}
          {hooks.error && <ErrorNote message={hooks.error} onRetry={hooks.reload} />}
          {hooks.data && (
            <Table head={["When", "Complaint", "Event", "Mock endpoint", "Attempts", "Status"]} empty={hooks.data.length === 0}>
              {hooks.data.map((h) => (
                <tr key={h.id}>
                  <td className="px-4 py-3 text-sm text-muted">{fmtDateTime(h.created_at)}</td>
                  <td className="px-4 py-3">{h.complaint_id ? <Link className="font-semibold text-primary hover:underline" to={`/staff/grievances/${h.complaint_id}`}>#{h.complaint_id}</Link> : "—"}</td>
                  <td className="px-4 py-3">{humanize(h.event)}</td>
                  <td className="px-4 py-3 text-sm">{h.mock_webhook_id ?? "—"}</td>
                  <td className="px-4 py-3 tabular-nums">{h.attempts}</td>
                  <td className="px-4 py-3"><Badge tone={tone[h.status]}>{label[h.status]}</Badge>{h.last_error && <p className="text-sm text-critical-dark">{h.last_error}</p>}</td>
                </tr>
              ))}
            </Table>
          )}
        </>
      )}
    </>
  );
}
