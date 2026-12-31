import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { fmtDateTime } from "../../lib/format";
import type { FollowupScan } from "../../lib/types";
import { PageHeader } from "../../components/StaffLayout";
import { Table } from "../../components/staff";
import { FOLLOWUP_META, REASON_LABEL } from "../../components/CaseExtras";
import { Badge, Button, Empty, ErrorNote, Panel, Spinner, inputClass, useLoad } from "../../components/ui";

const toLocalInput = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);

export function Followups() {
  const isAdmin = useAuth().user?.role === "admin";
  const list = useLoad(() => api.followups());
  const [asOf, setAsOf] = useState(() => toLocalInput(new Date()));
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<FollowupScan | null>(null);
  const [runs, setRuns] = useState<FollowupScan[]>([]);
  const [error, setError] = useState<string | null>(null);

  async function run() {
    setBusy(true);
    setError(null);
    try {
      const r = await api.scanFollowups(new Date(asOf).toISOString());
      setResult(r);
      setRuns((all) => [r, ...all].slice(0, 6));
      list.reload();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function later(hours: number) {
    setAsOf(toLocalInput(new Date(new Date(asOf).getTime() + hours * 3_600_000)));
  }

  const rows = list.data ?? [];
  const needPerson = rows.filter((f) => f.status === "escalated_human");

  return (
    <>
      <PageHeader
        title="Silent citizens"
        description="Questions waiting for a citizen's reply. SARA sends reminders and, when they go unanswered, asks a person to step in: after one reminder for urgent cases, after all reminders otherwise. Silence never closes a complaint or counts as agreement that it is fixed."
      />
      {error && <div className="mb-4"><ErrorNote message={error} /></div>}

      <div className="grid gap-6 xl:grid-cols-[1fr_22rem]">
        <Panel title={`Follow-ups${needPerson.length ? `, ${needPerson.length} need a person` : ""}`}>
          {list.loading && !list.data && <Spinner label="Loading…" />}
          {list.error && <ErrorNote message={list.error} onRetry={list.reload} />}
          {list.data && rows.length === 0 && (
            <Empty title="Nobody is waiting" body="Ask a citizen from the case view (“Waiting for the citizen”) to start one." />
          )}
          {rows.length > 0 && (
            <Table head={["Case", "Asking for", "Status", "Reminders", "Next step", "Case status"]}>
              {rows.map((f) => (
                <tr key={f.id} className={f.status === "escalated_human" ? "bg-critical-soft/40" : ""}>
                  <td className="px-4 py-2.5"><Link className="font-semibold text-primary hover:underline" to={`/staff/grievances/${f.complaint_id}`}>#{f.complaint_id}</Link></td>
                  <td className="px-4 py-2.5">{REASON_LABEL[f.reason]}{f.urgent && <span className="ml-1.5"><Badge tone="critical">Urgent</Badge></span>}</td>
                  <td className="px-4 py-2.5"><Badge tone={FOLLOWUP_META[f.status].tone}>{FOLLOWUP_META[f.status].label}</Badge></td>
                  <td className="px-4 py-2.5 tabular-nums">{f.reminder_count} of {f.urgent ? 1 : f.max_reminders}</td>
                  <td className="px-4 py-2.5 text-sm">{f.status === "answered" ? "—" : f.status === "escalated_human" ? "A person follows up" : fmtDateTime(f.next_action_at)}</td>
                  <td className="px-4 py-2.5 text-sm">{f.complaint_status}</td>
                </tr>
              ))}
            </Table>
          )}
        </Panel>

        <aside className="space-y-6">
          {isAdmin ? (
            <Panel title="Run reminders">
              <label className="block text-sm font-medium" htmlFor="as-of">Clock (change it to simulate time passing)</label>
              <input id="as-of" type="datetime-local" className={`${inputClass} mt-1`} value={asOf} onChange={(e) => setAsOf(e.target.value)} />
              <div className="mt-2 flex flex-wrap gap-2">
                <Button size="sm" variant="ghost" onClick={() => later(24)}>+1 day</Button>
                <Button size="sm" variant="ghost" onClick={() => later(72)}>+3 days</Button>
                <Button size="sm" variant="ghost" onClick={() => setAsOf(toLocalInput(new Date()))}>Now</Button>
              </div>
              <Button className="mt-3 w-full" busy={busy} onClick={run}>Process due follow-ups</Button>
              {result && (
                <p className="mt-3 text-sm" role="status">
                  At {fmtDateTime(result.as_of)}: {result.processed} due, {result.reminded} reminded, {result.flagged_human} sent to a person.
                </p>
              )}
              {runs.length > 0 && (
                <ol className="mt-3 space-y-1 border-t border-line pt-3 text-sm text-muted">
                  {runs.map((r, i) => (
                    <li key={i}>{fmtDateTime(r.as_of)}: {r.details.length ? r.details.map((d) => `#${d.complaint_id} ${d.action === "reminded" ? `reminder ${d.reminder_number}` : "→ person"}`).join(", ") : "nothing due"}</li>
                  ))}
                </ol>
              )}
            </Panel>
          ) : (
            <Panel title="Reminders"><p className="text-sm text-muted">An administrator runs reminders. Cases flagged “Needs a person” are yours to follow up by phone or visit.</p></Panel>
          )}
        </aside>
      </div>
    </>
  );
}
