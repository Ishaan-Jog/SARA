import { useEffect, useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import { AlertTriangle, Loader2 } from "lucide-react";
import type { ComplaintStatus, Queue } from "../lib/types";

type Variant = "primary" | "secondary" | "ghost" | "danger";
const variants: Record<Variant, string> = {
  primary: "bg-primary text-white hover:bg-primary-dark disabled:bg-primary/50",
  secondary: "bg-white text-primary border border-line hover:border-primary hover:bg-sky disabled:text-muted",
  ghost: "text-primary hover:bg-sky disabled:text-muted",
  danger: "bg-critical-dark text-white hover:bg-critical disabled:bg-critical/50",
};

export function Button({
  variant = "primary", busy, className = "", children, size = "md", ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; busy?: boolean; size?: "md" | "lg" | "sm" }) {
  const sizes = { sm: "h-9 px-3 text-sm", md: "h-11 px-4", lg: "h-13 px-6 text-lg" };
  return (
    <button
      className={`inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-[var(--radius-control)] font-semibold transition-colors disabled:cursor-not-allowed ${sizes[size]} ${variants[variant]} ${className}`}
      disabled={busy || rest.disabled}
      {...rest}
    >
      {busy && <Loader2 className="size-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

export function Spinner({ label }: { label: string }) {
  return (
    <div role="status" className="flex items-center gap-2 py-8 text-muted">
      <Loader2 className="size-5 animate-spin" aria-hidden /> {label}
    </div>
  );
}

export function ErrorNote({ message, onRetry, retryLabel = "Try again" }: { message: string; onRetry?: () => void; retryLabel?: string }) {
  return (
    <div role="alert" className="flex flex-wrap items-start gap-3 rounded-[var(--radius-control)] border border-critical/30 bg-critical-soft px-4 py-3 text-critical-dark">
      <AlertTriangle className="mt-1 size-4 shrink-0" aria-hidden />
      <p className="flex-1">{message}</p>
      {onRetry && <button className="font-semibold underline underline-offset-2" onClick={onRetry}>{retryLabel}</button>}
    </div>
  );
}

export function Empty({ title, body, action }: { title: string; body?: string; action?: ReactNode }) {
  return (
    <div className="rounded-[var(--radius-panel)] border border-dashed border-line bg-white px-6 py-12 text-center">
      <p className="text-lg font-semibold">{title}</p>
      {body && <p className="mx-auto mt-1 max-w-md text-muted">{body}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

type Tone = "neutral" | "info" | "teal" | "success" | "warning" | "critical" | "saffron";
const tones: Record<Tone, string> = {
  neutral: "bg-page text-muted border-line",
  info: "bg-sky text-primary border-primary/20",
  teal: "bg-teal-soft text-teal border-teal/25",
  success: "bg-success-soft text-success border-success/25",
  warning: "bg-warning-soft text-warning border-warning/30",
  critical: "bg-critical-soft text-critical-dark border-critical/30",
  saffron: "bg-saffron-soft text-[#8A5A12] border-saffron/40",
};

export function Badge({ tone = "neutral", children, icon }: { tone?: Tone; children: ReactNode; icon?: ReactNode }) {
  return (
    <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-sm font-medium leading-6 ${tones[tone]}`}>
      {icon}
      {children}
    </span>
  );
}

export const statusTone: Record<ComplaintStatus, Tone> = {
  Pending: "warning", Assigned: "info", "In Progress": "teal", Resolved: "success", Reopened: "saffron", Closed: "neutral",
};

export function StatusBadge({ status, label }: { status: ComplaintStatus; label?: string }) {
  return <Badge tone={statusTone[status]}>{label ?? status}</Badge>;
}

export const queueMeta: Record<Queue, { label: string; tone: Tone }> = {
  ROUTINE: { label: "Routine", tone: "neutral" },
  HUMAN_REVIEW: { label: "Human review", tone: "warning" },
  RESTRICTED_REVIEW: { label: "Restricted", tone: "critical" },
};

export function QueueBadge({ queue }: { queue: Queue }) {
  return <Badge tone={queueMeta[queue].tone}>{queueMeta[queue].label}</Badge>;
}

export function Panel({ title, aside, children, className = "" }: { title?: ReactNode; aside?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`rounded-[var(--radius-panel)] border border-line bg-white ${className}`}>
      {title && (
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-3">
          <h2 className="text-lg font-semibold">{title}</h2>
          {aside}
        </header>
      )}
      <div className="p-5">{children}</div>
    </section>
  );
}

/** Small async loader with loading / error / reload. */
export function useLoad<T>(load: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let live = true;
    setLoading(true);
    setError(null);
    load()
      .then((d) => live && setData(d))
      .catch((e: Error) => live && setError(e.message))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return { data, error, loading, reload: () => setTick((n) => n + 1), setData };
}

export function Field({ label, hint, children, htmlFor }: { label: string; hint?: string; children: ReactNode; htmlFor: string }) {
  return (
    <div className="space-y-1">
      <label htmlFor={htmlFor} className="block font-medium">{label}</label>
      {children}
      {hint && <p className="text-sm text-muted">{hint}</p>}
    </div>
  );
}

export const inputClass =
  "w-full rounded-[var(--radius-control)] border border-line bg-white px-3 py-2.5 text-ink placeholder:text-muted/70 focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/25";
