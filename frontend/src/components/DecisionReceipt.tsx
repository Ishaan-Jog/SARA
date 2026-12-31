import type { ReactNode } from "react";
import { FileCheck2 } from "lucide-react";
import { api } from "../lib/api";
import { fmtDateTime, humanize } from "../lib/format";
import { Badge, ErrorNote, Panel, Spinner, useLoad } from "./ui";

/* eslint-disable @typescript-eslint/no-explicit-any -- the receipt mirrors stored records of many shapes */
type Receipt = Record<string, any>;

const FACTOR = { T: "Time used", D: "Department load", H: "History of late cases", B: "Backlog" } as const;

function Source({ s }: { s?: string | null }) {
  return s ? <span className="ml-1 whitespace-nowrap rounded bg-line/50 px-1.5 py-0.5 text-xs text-muted" title="Stored record this came from">{s}</span> : null;
}

function Section({ n, title, children }: { n: number; title: string; children: ReactNode }) {
  return (
    <details open className="border-t border-line py-3 first:border-t-0">
      <summary className="cursor-pointer font-semibold">{n}. {title}</summary>
      <div className="mt-2 space-y-2 text-sm">{children}</div>
    </details>
  );
}

function Empty({ children }: { children: ReactNode }) {
  return <p className="text-muted">{children}</p>;
}

export function DecisionReceipt({ complaintId }: { complaintId: number }) {
  const data = useLoad(() => api.receipt(complaintId), [complaintId]);
  const r: Receipt | null = data.data;

  return (
    <Panel
      title={<span className="flex items-center gap-2"><FileCheck2 className="size-5" aria-hidden />AI decision receipt</span>}
      aside={r && <span className="text-sm text-muted">Generated {fmtDateTime(r.generated_at)}</span>}
    >
      <div className="px-5 py-3">
        {data.loading && !r && <Spinner label="Building receipt…" />}
        {data.error && <ErrorNote message={data.error} onRetry={data.reload} />}
        {r && (
          <>
            <p className="mb-2 text-sm text-muted">Built only from stored agent outputs and audit records. No AI writes this receipt; each line names the record it came from.</p>

            <Section n={1} title="What SARA understood">
              <p>Category: <strong>{r.understanding.category.name ?? "Unknown"}</strong>
                {r.understanding.category.official_id && <> (official {r.understanding.category.official_id})</>}, {r.understanding.category.how}.
                <Source s={r.understanding.category.source} /></p>
              <p>Location: <strong>{[r.understanding.location.locality, r.understanding.location.taluka, r.understanding.location.pincode].filter(Boolean).join(", ") || "not given"}</strong>.
                {" "}{r.understanding.location.how}.<Source s={r.understanding.location.source} /></p>
              {r.understanding.location.notes?.map((n: string, i: number) => <p key={i} className="text-muted">{n}</p>)}
            </Section>

            <Section n={2} title="Policy rule">
              <p><Badge tone={r.policy.verdict.startsWith("allowed") ? "success" : r.policy.verdict === "restricted" ? "critical" : "warning"}>{humanize(r.policy.verdict)}</Badge>
                {r.policy.rule && <> {r.policy.rule.rule_text} <span className="text-muted">({humanize(r.policy.rule.reason_code)}, {r.policy.rule.policy_version})</span><Source s={r.policy.rule.source} /></>}</p>
              {r.policy.rule && (
                <ul className="flex flex-wrap gap-2">
                  <li><Badge tone={r.policy.rule.external_ai_allowed ? "info" : "neutral"}>{r.policy.rule.external_ai_allowed ? "AI analysis allowed" : "No AI analysis"}</Badge></li>
                  <li><Badge tone={r.policy.rule.mask_identity ? "warning" : "neutral"}>{r.policy.rule.mask_identity ? "Identity masked" : "Identity not masked"}</Badge></li>
                  <li><Badge tone="neutral">{r.policy.rule.ai_may_propose_resolution ? "AI may propose a fix for an officer" : "AI may not propose a fix"}</Badge></li>
                </ul>
              )}
              {r.policy.later_policy_changes.map((h: any) => (
                <p key={h.source}>Policy {h.policy_version}: {humanize(h.reason_code)}{h.missing_fields?.length ? `, new questions: ${h.missing_fields.join(", ")}` : ""}<Source s={h.source} /></p>
              ))}
              {r.policy.escalations.map((e: any) => (
                <p key={e.source}>Escalated {humanize(e.from_level)} → {humanize(e.to_level)}: {e.reason} ({e.triggered_by})<Source s={e.source} /></p>
              ))}
            </Section>

            <Section n={3} title="Similar past grievances">
              <p className="text-muted">{r.history.search}.</p>
              {r.history.retrieved.length ? (
                <table className="w-full text-left">
                  <thead className="text-muted"><tr><th className="py-1 font-medium">Reference</th><th className="font-medium">Similarity</th><th className="font-medium">Category</th><th className="font-medium">Taluka</th><th className="font-medium">Used</th></tr></thead>
                  <tbody>
                    {r.history.retrieved.map((h: any) => (
                      <tr key={h.reference} className="border-t border-line">
                        <td className="py-1">{h.reference}</td>
                        <td>{Math.round(h.similarity * 100)}%</td>
                        <td>{h.subcategory ?? h.category ?? "—"}</td>
                        <td>{h.taluka ?? "—"}</td>
                        <td>{h.cited_in_recommendation ? <Badge tone="info">Cited</Badge> : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : <Empty>No past cases retrieved: {r.history.explanation ?? humanize(r.history.status)}.</Empty>}
              {r.history.recommendation && (
                <p>Advisory steps for the officer ({r.history.recommendation.steps?.length ?? 0}), citing {r.history.recommendation.cited_references?.join(", ") || "no case"}.<Source s={r.history.recommendation.source} /></p>
              )}
            </Section>

            <Section n={4} title="Duplicates">
              <p>{r.duplicates.summary}.<Source s={r.duplicates.source} /></p>
              {r.duplicates.proposals.map((p: any) => (
                <p key={p.source}>Case #{p.other_case}: similarity {Math.round(p.similarity * 100)}%, {Math.round(p.hours_apart)} h apart, score {p.score?.toFixed(2)}, <strong>{p.why}</strong><Source s={p.source} /></p>
              ))}
              <p className="text-muted">Rule: {r.duplicates.rule}.</p>
            </Section>

            <Section n={5} title="SLA risk">
              <p className="text-muted">{r.sla.formula}. {humanize(r.sla.note)}.</p>
              {r.sla.current ? (
                <>
                  <p>Score <strong>{r.sla.current.score}</strong> ({r.sla.current.level}){r.sla.score_at_analysis != null && <> · {r.sla.score_at_analysis} when the agent ran</>} · {r.sla.current.overdue ? "overdue" : `${Math.round(r.sla.current.remaining_hours)} h left`}</p>
                  <ul className="space-y-1">
                    {Object.entries(FACTOR).map(([k, label]) => (
                      <li key={k} className="flex items-center gap-2">
                        <span className="w-44">{label} ({k})</span>
                        <span className="h-2 flex-1 overflow-hidden rounded bg-line/60" aria-hidden><span className="block h-full bg-primary" style={{ width: `${Math.min(100, (r.sla.current.factors[k] ?? 0) * 100)}%` }} /></span>
                        <span className="w-28 text-right tabular-nums">{r.sla.current.factors[k]} → +{r.sla.current.contributions[k]}</span>
                      </li>
                    ))}
                  </ul>
                  {r.sla.current.alert_reasons?.map((a: string, i: number) => <p key={i}>{a}</p>)}
                  <p className="text-muted">{r.sla.current_source}; based on {r.sla.current.department_samples} past department cases.</p>
                </>
              ) : <Empty>Not scored (the case is closed or not eligible).</Empty>}
              {r.sla.alert && <p>Alert raised: {r.sla.alert.risk_level}<Source s={r.sla.alert.source} /></p>}
            </Section>

            <Section n={6} title="Actions">
              <div className="grid gap-4 md:grid-cols-3">
                <ActionList title="Proposed by AI" items={r.actions.proposed} render={(a) => <>{a.action}{a.status && <> · {humanize(a.status)}</>}{a.decided_by && <span className="text-muted"> ({a.decided_by})</span>}</>} />
                <ActionList title="Done or approved by a person" items={r.actions.approved_by_human} render={(a) => <>{a.decision} · {a.by ?? "unknown"}{a.at && <span className="text-muted"> · {fmtDateTime(a.at)}</span>}</>} />
                <ActionList title="Executed automatically" items={r.actions.executed} render={(a) => <>{a.action}{a.status && <> · {humanize(a.status)}</>}{a.why && <span className="block text-muted">{a.why}</span>}</>} />
              </div>
            </Section>

            <Section n={7} title="Unavailable or uncertain">
              {r.uncertain.length ? (
                <ul className="list-disc space-y-1 pl-5">
                  {r.uncertain.map((u: any, i: number) => <li key={i}><strong>{u.item}</strong>: {u.why}<Source s={u.source} /></li>)}
                </ul>
              ) : <Empty>Nothing missing or uncertain.</Empty>}
            </Section>
          </>
        )}
      </div>
    </Panel>
  );
}

function ActionList({ title, items, render }: { title: string; items: any[]; render: (a: any) => ReactNode }) {
  return (
    <div>
      <h3 className="mb-1 font-medium">{title}</h3>
      {items.length ? (
        <ul className="space-y-1.5">{items.map((a, i) => <li key={i}>{render(a)}<Source s={a.source} /></li>)}</ul>
      ) : <Empty>None.</Empty>}
    </div>
  );
}
