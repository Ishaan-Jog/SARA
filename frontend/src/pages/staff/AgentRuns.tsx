import { Fragment, useState } from "react";
import { Link } from "react-router-dom";
import { Play } from "lucide-react";
import { api } from "../../lib/api";
import { fmtDateTime, humanize } from "../../lib/format";
import type { RunStatus } from "../../lib/types";
import { PageHeader } from "../../components/StaffLayout";
import { Table, TraceLink, runTone } from "../../components/staff";
import { Badge, Button, ErrorNote, Panel, Spinner, useLoad } from "../../components/ui";

const PIPELINE = [
  ["Policy gate", "Category rules and sensitivity decide the queue and whether AI may see the text."],
  ["Embedding", "Only for allowed cases. Reused when the text has not changed."],
  ["Case memory", "Finds similar resolved cases and drafts cited steps."],
  ["Duplicates, SLA risk, recurrence", "Run side by side, each in its own transaction."],
  ["Decision", "Routine cases continue; others wait for a person."],
  ["Actions", "Recommendation, notices and a mock work order, all recorded with an AI audit entry."],
];

export function AgentRuns() {
  const [status, setStatus] = useState<RunStatus | "">("");
  const runs = useLoad(() => api.agentRuns(status || undefined), [status]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);

  async function process() {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const r = await api.processRuns();
      setMessage(r.jobs.length ? `Processed ${r.jobs.length} run(s): ${r.jobs.map((j) => `#${j.complaint_id} ${humanize(j.status).toLowerCase()}`).join(", ")}.` : "No runs were due.");
      runs.reload();
    } catch (e) {
      setError((e as Error).message === "AI services are not configured" ? "The server has no OpenAI key, so the agents cannot run. Add OPENAI_API_KEY to the backend settings." : (e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader title="Agent runs" description="Every confirmed complaint gets one durable run. Each run is traced in Langfuse with codes, scores and IDs only, never the citizen's text."
        actions={<Button onClick={process} busy={busy}><Play className="size-4" aria-hidden />Process due runs</Button>} />
      {message && <p role="status" className="mb-4 rounded-md bg-success-soft px-4 py-2 text-success">{message}</p>}
      {error && <div className="mb-4"><ErrorNote message={error} /></div>}

      <Panel title="How a run works" className="mb-6">
        <ol className="grid gap-4 sm:grid-cols-2 xl:grid-cols-6">
          {PIPELINE.map(([t, d], i) => (
            <li key={t} className="relative border-t-2 border-primary pt-3">
              <span className="text-sm font-semibold text-primary">Step {i + 1}</span>
              <p className="font-semibold">{t}</p>
              <p className="text-sm text-muted">{d}</p>
            </li>
          ))}
        </ol>
      </Panel>

      <div className="mb-3 flex items-center gap-3">
        <label htmlFor="run-status" className="text-sm text-muted">Show</label>
        <select id="run-status" className="rounded-md border border-line bg-white px-2 py-1.5" value={status} onChange={(e) => setStatus(e.target.value as RunStatus | "")}>
          <option value="">All runs</option>
          {(["queued", "running", "completed", "needs_review", "retry_pending", "failed"] as RunStatus[]).map((s) => <option key={s} value={s}>{humanize(s)}</option>)}
        </select>
      </div>
      {runs.loading && <Spinner label="Loading runs…" />}
      {runs.error && <ErrorNote message={runs.error} onRetry={runs.reload} />}
      {runs.data && (
        <Table head={["Complaint", "Status", "Queue", "Attempts", "Updated", "Trace", ""]} empty={runs.data.length === 0}>
          {runs.data.map((r) => (
            <Fragment key={r.run_id}>
              <tr className="hover:bg-page">
                <td className="px-4 py-3"><Link className="font-semibold text-primary hover:underline" to={`/staff/grievances/${r.complaint_id}`}>#{r.complaint_id}</Link></td>
                <td className="px-4 py-3"><Badge tone={runTone[r.status]}>{humanize(r.status)}</Badge>{r.last_error_code && <p className="text-sm text-critical-dark">{r.last_error_code}</p>}</td>
                <td className="px-4 py-3 text-sm">{r.result?.queue ? humanize(r.result.queue) : "—"}</td>
                <td className="px-4 py-3 tabular-nums">{r.attempts}{r.max_attempts ? `/${r.max_attempts}` : ""}</td>
                <td className="px-4 py-3 text-sm text-muted">{fmtDateTime(r.updated_at)}</td>
                <td className="px-4 py-3"><TraceLink trace={r.result?.trace} /></td>
                <td className="px-4 py-3 text-right">
                  {r.result && <button className="text-sm font-semibold text-primary hover:underline" aria-expanded={open === r.run_id} onClick={() => setOpen(open === r.run_id ? null : r.run_id)}>{open === r.run_id ? "Hide" : "Details"}</button>}
                </td>
              </tr>
              {open === r.run_id && r.result && (
                <tr>
                  <td colSpan={7} className="bg-page px-4 py-4">
                    <dl className="grid gap-x-8 gap-y-2 text-[0.95rem] md:grid-cols-2">
                      <div><dt className="text-muted">Policy</dt><dd>{humanize(r.result.queue)}: {humanize(r.result.reason_code)}</dd></div>
                      <div><dt className="text-muted">Case memory</dt><dd>{describe(r.result.case_memory)}</dd></div>
                      <div><dt className="text-muted">Duplicates</dt><dd>{describe(r.result.duplicates)}</dd></div>
                      <div><dt className="text-muted">SLA</dt><dd>{r.result.sla ? `${humanize(r.result.sla.status)}${r.result.sla.risk !== undefined ? `, risk ${r.result.sla.risk.toFixed(2)}` : ""}` : "—"}</dd></div>
                      <div><dt className="text-muted">Recurrence</dt><dd>{r.result.recurrence ? `${humanize(r.result.recurrence.status)}, ${r.result.recurrence.matches ?? 0} earlier match(es)` : "—"}</dd></div>
                      <div><dt className="text-muted">Actions</dt><dd className="flex flex-wrap gap-1.5">{(r.result.actions ?? []).map((a, i) => <Badge key={i} tone="info">{humanize(a)}</Badge>)}</dd></div>
                      <div className="md:col-span-2"><dt className="text-muted">Run ID</dt><dd className="break-all text-sm">{r.run_id}{r.result.trace?.trace_id ? `, trace ${r.result.trace.trace_id}` : ""}</dd></div>
                    </dl>
                  </td>
                </tr>
              )}
            </Fragment>
          ))}
        </Table>
      )}
    </>
  );
}

function describe(x?: Record<string, unknown>) {
  if (!x) return "—";
  return Object.entries(x)
    .filter(([, v]) => v !== null && v !== undefined && typeof v !== "object")
    .map(([k, v]) => `${humanize(k).toLowerCase()} ${typeof v === "number" && !Number.isInteger(v) ? v.toFixed(2) : String(v).replace(/_/g, " ")}`)
    .join(", ") || "—";
}
