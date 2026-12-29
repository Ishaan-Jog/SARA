import { useRef, useState } from "react";
import { CheckCircle2, FileUp, XCircle } from "lucide-react";
import { api, ApiError } from "../../lib/api";
import { fmtDateTime, humanize } from "../../lib/format";
import type { PolicyActivation, PolicyError } from "../../lib/types";
import { PageHeader } from "../../components/StaffLayout";
import { Table } from "../../components/staff";
import { Badge, Button, ErrorNote, Panel, Spinner, inputClass, useLoad } from "../../components/ui";

const SLOTS = [
  { field: "departments", file: "department_directory.csv", label: "Departments" },
  { field: "categories", file: "grievance_category_master.csv", label: "Categories and deadlines" },
  { field: "local_rules", file: "local_rules.csv", label: "Local rules (per taluka)" },
  { field: "fields", file: "fields.csv", label: "Questions for citizens" },
] as const;
type Slot = (typeof SLOTS)[number]["field"];

type Outcome =
  | { kind: "checked"; version: string; counts: Record<string, number | undefined> }
  | { kind: "applied"; result: PolicyActivation }
  | { kind: "rejected"; version: string; active: string | null; errors: PolicyError[]; applying: boolean };

export function LivePolicy() {
  const data = useLoad(() => Promise.all([api.activePolicy(), api.policyVersions()]));
  const [files, setFiles] = useState<Partial<Record<Slot, File>>>({});
  const [version, setVersion] = useState("");
  const [busy, setBusy] = useState<"check" | "apply" | null>(null);
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [error, setError] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);

  const active = data.data?.[0];
  const history = data.data?.[1];
  const nextVersion = active ? `V${(parseInt(active.version.slice(1), 10) || 1) + 1}` : "V2";
  const chosenVersion = version || nextVersion;
  const ready = SLOTS.every((s) => files[s.field]);

  function addFiles(list: FileList | null) {
    if (!list) return;
    const next = { ...files };
    for (const f of Array.from(list)) {
      const slot = SLOTS.find((s) => f.name.toLowerCase() === s.file || f.name.toLowerCase().endsWith(`/${s.file}`));
      if (slot) next[slot.field] = f;
    }
    setFiles(next);
    setOutcome(null);
  }

  async function send(apply: boolean) {
    setBusy(apply ? "apply" : "check");
    setError(null);
    setOutcome(null);
    try {
      const r = await api.checkPolicy(chosenVersion, files as Record<string, File>, apply);
      if (apply) {
        setOutcome({ kind: "applied", result: r });
        setFiles({});
        setVersion("");
        data.reload();
      } else {
        setOutcome({ kind: "checked", version: chosenVersion, counts: r.counts ?? {} });
      }
    } catch (e) {
      const body = e instanceof ApiError ? (e.body as { errors?: PolicyError[]; active_version?: string } | null) : null;
      if (body?.errors) {
        setOutcome({ kind: "rejected", version: chosenVersion, active: body.active_version ?? active?.version ?? null, errors: body.errors, applying: apply });
        if (apply) data.reload();
      } else {
        setError((e as Error).message);
      }
    } finally {
      setBusy(null);
    }
  }

  return (
    <>
      <PageHeader
        title="Live policy"
        description="Change who handles each kind of complaint, how long they have and what citizens are asked, while SARA keeps running. Open cases keep their ID and history; deadlines count from the original submission; citizens are asked only for what is missing. A broken update is explained and the current rules stay in force."
      />
      {data.loading && !data.data && <Spinner label="Loading…" />}
      {data.error && <ErrorNote message={data.error} onRetry={data.reload} />}

      {active && (
        <div className="mb-6 flex flex-wrap items-center gap-x-8 gap-y-2 rounded-[var(--radius-panel)] border border-line bg-white px-5 py-4">
          <div>
            <p className="text-sm text-muted">Rules in force</p>
            <p className="text-3xl font-bold text-navy">{active.version}</p>
          </div>
          {active.version === "V1"
            ? <p className="text-muted">The baseline catalog. No update has been applied yet.</p>
            : <p className="text-muted">Applied {fmtDateTime(active.activated_at)}: {active.summary.departments} departments, {active.summary.categories} categories, {active.summary.local_rules} local rules, {active.summary.fields} citizen questions.</p>}
        </div>
      )}

      <div className="grid gap-6 xl:grid-cols-[1fr_1fr]">
        <Panel title="Apply an update">
          <div className="flex flex-wrap items-end gap-3">
            <label className="text-sm font-medium">Version
              <input className={`${inputClass} mt-1 w-28`} value={version} placeholder={nextVersion} pattern="V[0-9]+"
                onChange={(e) => setVersion(e.target.value.toUpperCase().replace(/[^V0-9]/g, ""))} />
            </label>
            <input ref={picker} type="file" multiple accept=".csv,text/csv" className="sr-only" aria-label="Choose policy files"
              onChange={(e) => { addFiles(e.target.files); e.target.value = ""; }} />
            <Button variant="secondary" onClick={() => picker.current?.click()}><FileUp className="size-4" aria-hidden />Choose the four files</Button>
          </div>
          <ul className="mt-4 divide-y divide-line rounded-md border border-line">
            {SLOTS.map((s) => (
              <li key={s.field} className="flex items-center justify-between gap-3 px-3 py-2 text-[0.95rem]">
                <span>{s.label}<span className="block text-sm text-muted">{s.file}</span></span>
                {files[s.field]
                  ? <span className="flex items-center gap-1 text-sm text-success"><CheckCircle2 className="size-4" aria-hidden />{files[s.field]!.name}</span>
                  : <span className="text-sm text-muted">Not chosen</span>}
              </li>
            ))}
          </ul>
          <p className="mt-2 text-sm text-muted">Pick all four files at once; SARA matches them by name. Updates are meant to be applied in order (V2, then V3, then V4).</p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Button variant="secondary" disabled={!ready} busy={busy === "check"} onClick={() => send(false)}>Check without applying</Button>
            <Button disabled={!ready} busy={busy === "apply"} onClick={() => send(true)}>Apply {chosenVersion} now</Button>
          </div>
          {error && <div className="mt-4"><ErrorNote message={error} /></div>}
          {outcome && <OutcomeView outcome={outcome} />}
        </Panel>

        <Panel title="History">
          {history && history.log.length === 0 && <p className="text-muted">No updates yet.</p>}
          {history && history.log.length > 0 && (
            <ol className="space-y-3">
              {history.log.slice(0, 15).map((l) => (
                <li key={l.id} className="flex items-start justify-between gap-3 border-b border-line pb-3 last:border-0">
                  <span>
                    <span className="font-semibold">{l.version}</span>{" "}
                    <span className="text-sm text-muted">{fmtDateTime(l.created_at)}</span>
                    <span className="block text-sm text-muted">
                      {l.outcome === "activated" ? `${l.re_evaluated} open case(s) re-checked`
                        : l.outcome === "noop_idempotent" ? "Same files applied again: nothing changed"
                        : `${l.errors.length} problem(s): ${l.errors.slice(0, 2).map((e) => e.code).join(", ")}`}
                    </span>
                  </span>
                  <Badge tone={l.outcome === "activated" ? "success" : l.outcome === "rejected" ? "critical" : "neutral"}>
                    {l.outcome === "activated" ? "Applied" : l.outcome === "rejected" ? "Rejected" : "No change"}
                  </Badge>
                </li>
              ))}
            </ol>
          )}
        </Panel>
      </div>
    </>
  );
}

function OutcomeView({ outcome }: { outcome: Outcome }) {
  if (outcome.kind === "checked") {
    return (
      <p role="status" className="mt-4 flex gap-2 rounded-md bg-success-soft px-3 py-2 text-success">
        <CheckCircle2 className="mt-0.5 size-4 shrink-0" aria-hidden />
        {outcome.version} is valid: {outcome.counts.departments} departments, {outcome.counts.categories} categories, {outcome.counts.local_rules} local rules, {outcome.counts.fields} questions. Nothing was changed.
      </p>
    );
  }
  if (outcome.kind === "applied") {
    const r = outcome.result;
    return r.status === "noop_idempotent" ? (
      <p role="status" className="mt-4 rounded-md bg-sky px-3 py-2 text-primary">{r.version} was already in force with these exact files. Nothing changed and no work order was sent again.</p>
    ) : (
      <p role="status" className="mt-4 flex gap-2 rounded-md bg-success-soft px-3 py-2 text-success">
        <CheckCircle2 className="mt-0.5 size-4 shrink-0" aria-hidden />
        {r.version} is now in force. {r.re_evaluated} open case(s) re-checked, {r.work_orders_queued} work order(s) sent where the department or deadline changed, {r.missing_field_cases} case(s) now ask the citizen a question.
      </p>
    );
  }
  return (
    <div role="alert" className="mt-4 rounded-md border border-critical/30 bg-critical-soft p-3">
      <p className="flex gap-2 font-semibold text-critical-dark">
        <XCircle className="mt-0.5 size-4 shrink-0" aria-hidden />
        {outcome.version} {outcome.applying ? "was rejected" : "has problems"}. {outcome.active ? `${outcome.active} stays in force.` : ""} Nothing was changed.
      </p>
      <div className="mt-3">
        <Table head={["File", "Row", "Item", "Problem", "What to fix"]}>
          {outcome.errors.map((e, i) => (
            <tr key={i} className="align-top">
              <td className="px-4 py-2 text-sm">{e.file}</td>
              <td className="px-4 py-2 tabular-nums">{e.row}</td>
              <td className="px-4 py-2 text-sm">{e.key || "—"}</td>
              <td className="px-4 py-2 text-sm font-semibold">{humanize(e.code)}</td>
              <td className="px-4 py-2 text-sm">{e.message}</td>
            </tr>
          ))}
        </Table>
      </div>
    </div>
  );
}
