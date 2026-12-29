import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { GitMerge } from "lucide-react";
import { api } from "../../lib/api";
import { fmtDateTime, relativeDeadline } from "../../lib/format";
import type { DuplicateProposal, Incident } from "../../lib/types";
import { PageHeader } from "../../components/StaffLayout";
import { Table } from "../../components/staff";
import { Button, Empty, ErrorNote, Panel, Spinner, StatusBadge, inputClass, useLoad } from "../../components/ui";

export function Duplicates() {
  const proposals = useLoad(() => api.proposals());
  const [incident, setIncident] = useState<Incident | null>(null);
  const [incidentId, setIncidentId] = useState("");
  const [proposeId, setProposeId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function openIncident(id: number) {
    setError(null);
    try {
      setIncident(await api.incident(id));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function propose(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.propose(Number(proposeId));
      proposals.reload();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader title="Duplicate incidents" description="Reports of the same problem in the same place are grouped under one incident so one crew can fix it. Every citizen keeps their own complaint number and tracking. Nothing is deleted or merged away." />
      {error && <div className="mb-4"><ErrorNote message={error} /></div>}

      <div className="grid gap-6 xl:grid-cols-[1.6fr_1fr]">
        <Panel title="Waiting for a decision">
          {proposals.loading && <Spinner label="Loading…" />}
          {proposals.error && <ErrorNote message={proposals.error} onRetry={proposals.reload} />}
          {proposals.data && proposals.data.length === 0 && <Empty title="No pending matches" body="The agent proposes matches when a new report closely resembles a recent one nearby." />}
          {proposals.data && proposals.data.length > 0 && (
            <Table head={["New report", "Looks like", "Score", "Text similarity", "Hours apart", "Decision"]}>
              {proposals.data.map((p) => <ProposalRow key={p.id} p={p} onDone={(incidentId) => { proposals.reload(); if (incidentId) void openIncident(incidentId); }} />)}
            </Table>
          )}
          <p className="mt-3 text-sm text-muted">Score = 0.8 × text similarity + 0.2 × closeness in time (within 72 h). Category, department and place must match.</p>
        </Panel>

        <div className="space-y-6">
          <Panel title="Look up">
            <form onSubmit={propose} className="flex flex-col gap-2">
              <input aria-label="Complaint number" inputMode="numeric" placeholder="Complaint #" className={inputClass} value={proposeId} onChange={(e) => setProposeId(e.target.value)} />
              <Button type="submit" variant="secondary" busy={busy} disabled={!proposeId}>Find matches</Button>
            </form>
            <form onSubmit={(e) => { e.preventDefault(); void openIncident(Number(incidentId)); }} className="mt-4 flex flex-col gap-2 border-t border-line pt-4">
              <input aria-label="Incident number" inputMode="numeric" placeholder="Incident #" className={inputClass} value={incidentId} onChange={(e) => setIncidentId(e.target.value)} />
              <Button type="submit" variant="secondary" disabled={!incidentId}>Open incident</Button>
            </form>
          </Panel>

          {incident && (
            <Panel title={<span className="flex items-center gap-2"><GitMerge className="size-4.5 text-teal" aria-hidden />Incident #{incident.id}</span>}>
              <p className="text-sm text-muted">Created {fmtDateTime(incident.created_at)}. Root report <Link className="font-semibold text-primary hover:underline" to={`/staff/grievances/${incident.root_complaint_id}`}>#{incident.root_complaint_id}</Link>.</p>
              <ul className="mt-3 space-y-2 border-l-2 border-teal pl-4">
                {incident.members.map((m) => (
                  <li key={m.complaint_id} className="flex flex-wrap items-center justify-between gap-2">
                    <Link className="font-semibold text-primary hover:underline" to={`/staff/grievances/${m.complaint_id}`}>#{m.complaint_id}{m.complaint_id === incident.root_complaint_id ? " (root)" : ""}</Link>
                    <span className="flex items-center gap-2 text-sm text-muted"><StatusBadge status={m.status} />{relativeDeadline(m.sla_deadline)}</span>
                  </li>
                ))}
              </ul>
              <p className="mt-3 text-sm text-muted">{incident.members.length} citizens, {incident.members.length} separate complaints, each tracked on its own.</p>
            </Panel>
          )}
        </div>
      </div>
    </>
  );
}

function ProposalRow({ p, onDone }: { p: DuplicateProposal; onDone: (incidentId: number | null) => void }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function decide(decision: "approve" | "reject") {
    setBusy(decision);
    setError(null);
    try {
      const r = await api.decide(p.id, decision, note.trim());
      onDone(r.incident_id);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }
  return (
    <tr className="align-top">
      <td className="px-4 py-3"><Link className="font-semibold text-primary hover:underline" to={`/staff/grievances/${p.incoming_id}`}>#{p.incoming_id}</Link></td>
      <td className="px-4 py-3"><Link className="font-semibold text-primary hover:underline" to={`/staff/grievances/${p.anchor_id}`}>#{p.anchor_id}</Link></td>
      <td className="px-4 py-3 font-semibold tabular-nums">{p.duplicate_score.toFixed(2)}</td>
      <td className="px-4 py-3 tabular-nums">{p.semantic_similarity.toFixed(2)}</td>
      <td className="px-4 py-3 tabular-nums">{p.hours_apart?.toFixed(1) ?? "—"}</td>
      <td className="min-w-64 px-4 py-3">
        <input aria-label={`Note for match ${p.id}`} placeholder="Reason (required)" className={`${inputClass} py-1.5`} value={note} onChange={(e) => setNote(e.target.value)} />
        <div className="mt-2 flex gap-2">
          <Button size="sm" busy={busy === "approve"} disabled={!note.trim()} onClick={() => decide("approve")}>Group</Button>
          <Button size="sm" variant="secondary" busy={busy === "reject"} disabled={!note.trim()} onClick={() => decide("reject")}>Not the same</Button>
        </div>
        {error && <p className="mt-1 text-sm text-critical-dark">{error}</p>}
      </td>
    </tr>
  );
}
