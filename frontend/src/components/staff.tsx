import { useState } from "react";
import { Check, Copy, ExternalLink } from "lucide-react";
import type { Risk, TraceInfo } from "../lib/types";
import { Badge } from "./ui";

const FACTOR_INFO: { key: keyof Risk["factors"]; label: string; weight: number; help: string }[] = [
  { key: "T", label: "Time used", weight: 0.4, help: "Share of the SLA window already elapsed" },
  { key: "D", label: "Department history", weight: 0.3, help: "How often this department missed deadlines before" },
  { key: "H", label: "Category history", weight: 0.2, help: "How often this kind of problem ran late before" },
  { key: "B", label: "Current backlog", weight: 0.1, help: "Open work for the department against its capacity" },
];

export const riskTone = { normal: "neutral", watch: "warning", high: "critical" } as const;
export const riskLabel = { normal: "Normal", watch: "Watch", high: "High risk" } as const;

/** R = 0.4T + 0.3D + 0.2H + 0.1B, shown factor by factor. A prediction, not a breach. */
export function RiskBreakdown({ risk, compact = false }: { risk: Risk; compact?: boolean }) {
  return (
    <div>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-2xl font-bold tabular-nums text-navy">{risk.score.toFixed(2)}</span>
        <Badge tone={riskTone[risk.level]}>{riskLabel[risk.level]}</Badge>
        {risk.overdue ? <Badge tone="critical">Deadline missed</Badge> : <span className="text-sm text-muted">Predicted risk, not a breach</span>}
      </div>
      <ul className={`mt-3 space-y-2 ${compact ? "text-sm" : ""}`}>
        {FACTOR_INFO.map((f) => {
          const value = risk.factors[f.key] ?? 0;
          return (
            <li key={f.key} title={f.help}>
              <div className="flex justify-between gap-2">
                <span>{f.label} <span className="text-muted">× {f.weight}</span></span>
                <span className="tabular-nums text-muted">{value.toFixed(2)} → {(risk.contributions[f.key] ?? 0).toFixed(2)}</span>
              </div>
              <div className="mt-1 h-2 rounded-full bg-page" aria-hidden>
                <div className="h-2 rounded-full bg-primary" style={{ width: `${Math.min(100, value * 100)}%` }} />
              </div>
            </li>
          );
        })}
      </ul>
      {!compact && (
        <div className="mt-3 space-y-1 text-sm">
          <p className="text-muted">{risk.elapsed_hours.toFixed(1)} h elapsed, {risk.remaining_hours.toFixed(1)} h remaining.</p>
          {risk.alert_reasons.length > 0 && <p>Why flagged: {risk.alert_reasons.map((r) => r.replace(/_/g, " ")).join(", ")}.</p>}
          {risk.recommendation && <p>Suggested: {risk.recommendation}</p>}
          {risk.warnings.length > 0 && <p className="text-warning">Data caveats: {risk.warnings.join("; ")}</p>}
        </div>
      )}
    </div>
  );
}

/** Opens or copies the Langfuse link the API stored. Never builds or guesses one. */
export function TraceLink({ trace }: { trace?: TraceInfo | null }) {
  const [copied, setCopied] = useState(false);
  if (!trace?.url) {
    return <span className="text-sm text-muted">{trace?.trace_id ? "Trace recorded (no public link)" : "Trace unavailable"}</span>;
  }
  return (
    <span className="inline-flex flex-wrap items-center gap-3 text-sm">
      <a href={trace.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-semibold text-primary hover:underline">
        <ExternalLink className="size-4" aria-hidden /> Open trace
      </a>
      <button className="inline-flex items-center gap-1 font-medium text-primary hover:underline"
        onClick={() => { void navigator.clipboard?.writeText(trace.url!); setCopied(true); }}>
        {copied ? <Check className="size-4" aria-hidden /> : <Copy className="size-4" aria-hidden />}{copied ? "Copied" : "Copy link"}
      </button>
    </span>
  );
}

export const runTone = {
  queued: "neutral", running: "info", completed: "success", needs_review: "warning", retry_pending: "saffron", failed: "critical",
} as const;

export function Table({ head, children, empty }: { head: string[]; children: React.ReactNode; empty?: boolean }) {
  return (
    <div className="overflow-x-auto rounded-[var(--radius-panel)] border border-line bg-white">
      <table className="w-full min-w-[44rem] text-left text-[0.95rem]">
        <thead className="border-b border-line bg-page text-sm text-muted">
          <tr>{head.map((h) => <th key={h} scope="col" className="px-4 py-2.5 font-medium">{h}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-line">{children}</tbody>
      </table>
      {empty && <p className="px-4 py-8 text-center text-muted">Nothing here yet.</p>}
    </div>
  );
}
