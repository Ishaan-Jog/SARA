const formats = (lang: string) => ({
  date: new Intl.DateTimeFormat(lang, { day: "numeric", month: "short", year: "numeric" }),
  time: new Intl.DateTimeFormat(lang, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }),
});
const dates = { en: formats("en-IN"), mr: formats("mr-IN"), hi: formats("hi-IN") };

export const fmtDate = (iso?: string | null, lang: keyof typeof dates = "en") => (iso ? dates[lang].date.format(new Date(iso)) : "—");
export const fmtDateTime = (iso?: string | null, lang: keyof typeof dates = "en") => (iso ? dates[lang].time.format(new Date(iso)) : "—");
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

/** Trim and uppercase a public registration number before lookup. */
export const normalizeRegistrationNumber = (value?: string | null) =>
  value ? value.trim().replace(/\s+/g, "").toUpperCase() : "";
