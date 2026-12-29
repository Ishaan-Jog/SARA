const dateFmt = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric" });
const dateTimeFmt = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export const fmtDate = (iso?: string | null) => (iso ? dateFmt.format(new Date(iso)) : "—");
export const fmtDateTime = (iso?: string | null) => (iso ? dateTimeFmt.format(new Date(iso)) : "—");
export const pct = (v?: number | null) => (v === null || v === undefined ? "—" : `${Math.round(v * 100)}%`);

export function hoursUntil(iso?: string | null): number | null {
  if (!iso) return null;
  return (new Date(iso).getTime() - Date.now()) / 36e5;
}

export function relativeDeadline(iso?: string | null): string {
  const h = hoursUntil(iso);
  if (h === null) return "No deadline";
  const abs = Math.abs(h);
  const span = abs >= 48 ? `${Math.round(abs / 24)} days` : `${Math.max(1, Math.round(abs))} h`;
  return h >= 0 ? `due in ${span}` : `overdue by ${span}`;
}

/** Machine codes like ELIGIBLE_ROUTINE or work_order_dispatched → readable words. */
export const humanize = (code?: string | null) =>
  code ? code.replace(/[_.]+/g, " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase()) : "—";
