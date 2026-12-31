import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { MapPin, Wrench } from "lucide-react";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { fmtDate, fmtDateTime } from "../../lib/format";
import type { Hotspot, HotspotClass, HotspotIncident, HotspotScan, Inspection } from "../../lib/types";
import { PageHeader } from "../../components/StaffLayout";
import { ImpactMap } from "../../components/ImpactMap";
import { Badge, Button, Empty, ErrorNote, Panel, Spinner, inputClass, useLoad } from "../../components/ui";

const CLASS_META: Record<HotspotClass, { label: string; tone: "critical" | "warning" | "neutral" }> = {
  recurring: { label: "Returns after repair", tone: "critical" },
  persistent_unrepaired: { label: "Repeats, never repaired", tone: "warning" },
  single_incident: { label: "One incident, many reports", tone: "neutral" },
};
const LEVEL_TONE = { high: "critical", medium: "warning", low: "neutral" } as const;

export function Hotspots() {
  const isAdmin = useAuth().user?.role === "admin";
  const [params] = useSearchParams();
  const [lookback, setLookback] = useState(365);
  const [showSingle, setShowSingle] = useState(Boolean(params.get("locality")));
  const [showUnrepaired, setShowUnrepaired] = useState(false);
  const [history, setHistory] = useState(true);
  const [asOf, setAsOf] = useState("");
  const filter = { taluka: params.get("taluka") ?? undefined, locality: params.get("locality") ?? undefined };

  const list = useLoad(
    () => api.hotspots({ lookback_days: lookback, include_single: showSingle, include_unrepaired: showUnrepaired,
                         include_history: history, as_of: asOf ? `${asOf}T23:59:59Z` : undefined, ...filter }),
    [lookback, showSingle, showUnrepaired, history, asOf, filter.taluka, filter.locality],
  );
  const queue = useLoad(() => api.inspections("proposed"));
  const decided = useLoad(() => Promise.all([api.inspections("approved"), api.inspections("rejected")]));
  const reloadAll = () => { list.reload(); queue.reload(); decided.reload(); };

  return (
    <>
      <PageHeader
        title="Recurring hotspots"
        description="Places where the same problem comes back after it was repaired. Several reports of one incident are kept apart from separate incidents months apart. Each pattern cites its cases and suggests a possible cause; an officer decides whether to inspect."
      />

      <div className="mb-5 flex flex-wrap items-end gap-x-5 gap-y-3 rounded-[var(--radius-panel)] border border-line bg-white px-5 py-4">
        <label className="flex flex-col text-sm font-medium">
          Look back
          <select className={`${inputClass} mt-1 w-40`} value={lookback} onChange={(e) => setLookback(Number(e.target.value))}>
            <option value={180}>6 months</option>
            <option value={365}>1 year</option>
            <option value={730}>2 years</option>
            <option value={1095}>3 years</option>
          </select>
        </label>
        <label className="flex flex-col text-sm font-medium">
          As of (simulated date)
          <input type="date" className={`${inputClass} mt-1 w-44`} value={asOf} onChange={(e) => setAsOf(e.target.value)} />
        </label>
        <fieldset className="flex flex-col gap-1 text-sm">
          <legend className="sr-only">What to show</legend>
          <Check checked={showSingle} onChange={setShowSingle}>One incident reported many times</Check>
          <Check checked={showUnrepaired} onChange={setShowUnrepaired}>Repeats with no repair in between</Check>
          <Check checked={history} onChange={setHistory}>Include synthetic history</Check>
        </fieldset>
        {(filter.taluka || filter.locality) && (
          <p className="text-sm text-muted">
            Showing {[filter.locality, filter.taluka].filter(Boolean).join(", ")} only. <Link className="font-semibold text-primary hover:underline" to="/staff/hotspots">Show all places</Link>
          </p>
        )}
        {isAdmin && <ScanButton asOf={asOf} lookback={lookback} onDone={reloadAll} />}
      </div>

      {/* Grievance impact map: admins only (officers keep the hotspot cards). */}
      {isAdmin && list.data && <div className="mb-6"><ImpactMap hotspots={list.data.hotspots} /></div>}

      <div className="grid gap-6 xl:grid-cols-[1fr_22rem]">
        <div className="space-y-5">
          {list.loading && !list.data && <Spinner label="Looking for patterns…" />}
          {list.error && <ErrorNote message={list.error} onRetry={list.reload} />}
          {list.data && (
            <p className="text-sm text-muted">
              {list.data.count} {list.data.count === 1 ? "place" : "places"} as of {fmtDate(list.data.as_of)}. Reports within {list.data.same_incident_days} days of each other, before a repair, count as one incident.
              A new incident at least {list.data.min_return_days} days after a repair is a return; a related problem (a leak, then a pothole) counts if it starts within {list.data.link_days} days.
            </p>
          )}
          {list.data && list.data.hotspots.length === 0 && (
            <Empty title="No recurring problems found" body="Nothing in this period came back after a repair. Try a longer look-back or show single incidents to compare." />
          )}
          {list.data?.hotspots.map((h) => <HotspotCard key={h.key} h={h} />)}
        </div>

        <aside className="space-y-6">
          <Panel title="Inspections to decide">
            {queue.loading && !queue.data && <Spinner label="Loading…" />}
            {queue.error && <ErrorNote message={queue.error} onRetry={queue.reload} />}
            {queue.data && queue.data.length === 0 && (
              <p className="text-sm text-muted">{isAdmin ? "Nothing proposed. Use “Propose inspections” to turn recurring hotspots into proposals." : "Nothing waiting for your department."}</p>
            )}
            <ul className="space-y-4">
              {queue.data?.map((i) => <InspectionItem key={i.id} i={i} onDone={reloadAll} />)}
            </ul>
          </Panel>
          {decided.data && (decided.data[0].length > 0 || decided.data[1].length > 0) && (
            <Panel title="Decided">
              <ul className="space-y-2 text-sm">
                {[...decided.data[0], ...decided.data[1]].sort((a, b) => (b.reviewed_at ?? "").localeCompare(a.reviewed_at ?? "")).slice(0, 10).map((i) => (
                  <li key={i.id} className="flex items-start justify-between gap-2">
                    <span>{i.locality}, {i.taluka}<span className="block text-muted">{i.review_note}</span></span>
                    <Badge tone={i.status === "approved" ? "success" : "neutral"}>{i.status === "approved" ? "Approved" : "Rejected"}</Badge>
                  </li>
                ))}
              </ul>
            </Panel>
          )}
        </aside>
      </div>
    </>
  );
}

function Check({ checked, onChange, children }: { checked: boolean; onChange: (v: boolean) => void; children: string }) {
  return (
    <label className="inline-flex items-center gap-2">
      <input type="checkbox" className="size-4 accent-[var(--color-primary)]" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      {children}
    </label>
  );
}

function ScanButton({ asOf, lookback, onDone }: { asOf: string; lookback: number; onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<HotspotScan | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function run() {
    setBusy(true);
    setError(null);
    try {
      setResult(await api.scanHotspots(asOf ? `${asOf}T23:59:59Z` : undefined, lookback));
      onDone();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="ml-auto flex flex-col items-end gap-1">
      <Button variant="secondary" busy={busy} onClick={run}>Propose inspections</Button>
      {result && <p className="text-sm text-muted">{result.proposed} new, {result.refreshed} updated, {result.unchanged} unchanged{result.below_threshold ? `, ${result.below_threshold} below 50% confidence` : ""}.</p>}
      {error && <p className="text-sm text-critical-dark">{error}</p>}
    </div>
  );
}

function CaseRef({ r }: { r: { ref: string; complaint_id: number | null } }) {
  if (r.complaint_id) return <Link className="font-semibold text-primary hover:underline" to={`/staff/grievances/${r.complaint_id}`}>{r.ref}</Link>;
  return <span className="font-medium" title="Synthetic history case">{r.ref}</span>;
}

function HotspotCard({ h }: { h: Hotspot }) {
  const meta = CLASS_META[h.classification];
  return (
    <Panel
      title={<span className="flex items-center gap-2"><MapPin className="size-4.5 text-primary" aria-hidden />{h.area.locality}, {h.area.taluka}</span>}
      aside={
        <span className="flex flex-wrap items-center gap-2">
          {h.confidence && <Badge tone={LEVEL_TONE[h.confidence.level]}>{h.confidence.level} confidence, {Math.round(h.confidence.score * 100)}%</Badge>}
          <Badge tone={meta.tone}>{meta.label}</Badge>
        </span>
      }
    >
      <p className="text-sm text-muted">
        {h.categories.map((c) => `${c.name} (${c.code})`).join(" and ")}
        {h.area.pincodes.length > 0 && <>, PIN {h.area.pincodes.join(", ")}</>}
      </p>
      <p className="mt-2 font-medium text-ink">{h.explanation}</p>

      <Timeline h={h} />

      {h.hypothesis && (
        <div className="mt-4 grid gap-4 md:grid-cols-2">
          <div>
            <h3 className="text-sm font-semibold text-navy">Possible cause</h3>
            <p className="mt-1">{h.hypothesis.cause}</p>
          </div>
          <div>
            <h3 className="text-sm font-semibold text-navy">Proposed preventive inspection</h3>
            <p className="mt-1">{h.hypothesis.inspection}</p>
            <InspectionState h={h} />
          </div>
        </div>
      )}

      <details className="mt-4 rounded-md border border-line">
        <summary className="cursor-pointer px-3 py-2 text-sm font-semibold text-primary">Cases, dates and uncertainty</summary>
        <div className="space-y-4 border-t border-line px-3 py-3">
          <ol className="space-y-3">
            {h.incidents.map((i) => (
              <li key={i.number} className="text-sm">
                <p className="font-semibold">
                  Incident {i.number}: {i.category_name}, reported {i.first_reported === i.last_reported ? fmtDate(i.first_reported) : `${fmtDate(i.first_reported)} – ${fmtDate(i.last_reported)}`}
                  {i.repaired_on ? `, repaired ${fmtDate(i.repaired_on)}` : ", not repaired"}
                </p>
                {i.note && <p className="text-muted">{i.note}</p>}
                <p className="mt-0.5 flex flex-wrap gap-x-2">
                  {i.reports.map((r) => <CaseRef key={r.ref} r={r} />)}
                </p>
              </li>
            ))}
          </ol>
          {h.confidence && <p className="text-sm text-muted">Confidence comes from: {h.confidence.factors.join("; ")}.</p>}
          <div>
            <h3 className="text-sm font-semibold text-navy">What could make this wrong</h3>
            <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm text-muted">
              {h.uncertainty.map((u) => <li key={u}>{u}</li>)}
            </ul>
          </div>
        </div>
      </details>
    </Panel>
  );
}

function InspectionState({ h }: { h: Hotspot }) {
  const i = h.inspection;
  if (!i) return <p className="mt-2 text-sm text-muted">Not proposed yet. An administrator turns hotspots into proposals.</p>;
  if (i.status === "proposed") return <p className="mt-2 text-sm"><Badge tone="warning">Waiting for a decision</Badge> <span className="text-muted">in the list of inspections to decide</span></p>;
  return <p className="mt-2 text-sm"><Badge tone={i.status === "approved" ? "success" : "neutral"}>{i.status === "approved" ? "Inspection approved" : "Inspection rejected"}</Badge> <span className="text-muted">{fmtDateTime(i.reviewed_at)}</span></p>;
}

/** Incidents on one time axis: a bar from first report to repair, a dot per report, a mark at the repair. */
function Timeline({ h }: { h: Hotspot }) {
  const day = (iso: string) => new Date(`${iso}T00:00:00Z`).getTime();
  const ends = h.incidents.flatMap((i) => [day(i.first_reported), day(i.repaired_on ?? i.last_reported)]);
  const start = Math.min(...ends);
  const end = Math.max(...ends);
  const span = Math.max(end - start, 86_400_000 * 3);
  const x = (iso: string) => ((day(iso) - start) / span) * 100;
  const rows = h.incidents.length;
  const label = (i: HotspotIncident) =>
    [i.after_repair && i.days_after_repair !== null ? `back after ${i.days_after_repair} days` : null,
     i.report_count > 1 ? `${i.report_count} reports` : null].filter(Boolean).join(", ");
  const tone = (i: HotspotIncident) => (i.after_repair ? "var(--color-critical)" : i.repaired_on ? "var(--color-teal)" : "var(--color-muted)");

  return (
    <figure className="mt-4" aria-label={`Timeline of ${rows} incidents from ${fmtDate(h.first_reported)} to ${fmtDate(h.last_reported)}`}>
      <div className="relative ml-24 mr-6" style={{ height: rows * 34 + 8 }}>
        {h.incidents.map((i, row) => {
          const left = x(i.first_reported);
          const right = x(i.repaired_on ?? i.last_reported);
          const top = row * 34 + 10;
          return (
            <div key={i.number}>
              <span className="absolute -ml-24 w-22 text-right text-xs font-medium text-muted" style={{ top: top - 6 }}>
                Incident {i.number}
              </span>
              <span
                className="absolute h-1.5 rounded-full"
                style={{ left: `${left}%`, width: `max(${right - left}%, 10px)`, top, background: tone(i), opacity: i.repaired_on ? 1 : 0.45 }}
              />
              {i.reports.map((r, n) => (
                <span
                  key={r.ref}
                  title={`${r.ref}, reported ${fmtDate(r.reported_on)}`}
                  className="absolute size-2.5 rounded-full border-2 border-white"
                  style={{ left: `calc(${x(r.reported_on)}% - 5px + ${n * 3}px)`, top: top - 2, background: tone(i) }}
                />
              ))}
              {i.repaired_on && (
                <Wrench
                  aria-label={`Repaired ${fmtDate(i.repaired_on)}`}
                  className="absolute size-3.5 text-success"
                  style={{ left: `calc(${right}% + 4px)`, top: top - 5 }}
                />
              )}
              {label(i) && (
                <span
                  className={`absolute whitespace-nowrap text-xs font-semibold ${i.after_repair ? "text-critical-dark" : "text-muted"}`}
                  style={left > 70 ? { right: `${100 - right}%`, top: top + 6 } : { left: `${left}%`, top: top + 6 }}
                >
                  {label(i)}
                </span>
              )}
            </div>
          );
        })}
      </div>
      <figcaption className="ml-24 mr-6 mt-1 flex justify-between border-t border-line pt-1 text-xs text-muted">
        <span>{fmtDate(new Date(start).toISOString())}</span>
        <span>
          <span className="mr-3"><span className="mr-1 inline-block size-2 rounded-full bg-teal align-middle" />first incident</span>
          <span className="mr-3"><span className="mr-1 inline-block size-2 rounded-full bg-critical align-middle" />returned after repair</span>
          <Wrench className="mr-1 inline size-3 text-success" aria-hidden />repair
        </span>
        <span>{fmtDate(new Date(end).toISOString())}</span>
      </figcaption>
    </figure>
  );
}

function InspectionItem({ i, onDone }: { i: Inspection; onDone: () => void }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function decide(e: { preventDefault(): void }, decision: "approve" | "reject") {
    e.preventDefault();
    setBusy(decision);
    setError(null);
    try {
      await api.decideInspection(i.id, decision, note);
      onDone();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(null);
    }
  }
  const cases = i.evidence.flatMap((e) => e.cases);
  return (
    <li className="border-b border-line pb-4 last:border-0 last:pb-0">
      <p className="font-semibold">{i.locality}, {i.taluka}</p>
      <p className="text-sm text-muted">{i.department_name ?? "No department"}, {i.confidence_level} confidence ({Math.round(i.confidence * 100)}%)</p>
      <p className="mt-1 text-sm">{i.inspection}</p>
      <p className="mt-1 text-sm text-muted">{i.evidence.length} incidents, cases {cases.slice(0, 6).join(", ")}{cases.length > 6 ? ` and ${cases.length - 6} more` : ""}</p>
      <form className="mt-2 flex flex-col gap-2" onSubmit={(e) => decide(e, "approve")}>
        <label className="sr-only" htmlFor={`note-${i.id}`}>Decision note</label>
        <input id={`note-${i.id}`} className={inputClass} placeholder="Note for the record (at least 5 characters)" value={note} onChange={(e) => setNote(e.target.value)} />
        <div className="flex gap-2">
          <Button type="submit" busy={busy === "approve"} disabled={note.trim().length < 5 || busy !== null}>Approve inspection</Button>
          <Button type="button" variant="secondary" busy={busy === "reject"} disabled={note.trim().length < 5 || busy !== null} onClick={(e) => decide(e, "reject")}>Reject</Button>
        </div>
        {error && <p className="text-sm text-critical-dark">{error}</p>}
      </form>
    </li>
  );
}
