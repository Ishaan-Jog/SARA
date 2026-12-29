import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Search } from "lucide-react";
import { api } from "../../lib/api";
import { useI18n } from "../../lib/i18n";
import { fmtDate } from "../../lib/format";
import type { ComplaintStatus } from "../../lib/types";
import { Empty, ErrorNote, Spinner, StatusBadge, inputClass, useLoad } from "../../components/ui";

const FILTERS: (ComplaintStatus | "all")[] = ["all", "Pending", "Assigned", "In Progress", "Resolved", "Reopened", "Closed"];

export function MyComplaints() {
  const { t, status } = useI18n();
  const { data, error, loading, reload } = useLoad(() => api.allComplaints());
  const categories = useLoad(() => api.categories());
  const [filter, setFilter] = useState<ComplaintStatus | "all">("all");
  const [query, setQuery] = useState("");
  const [newest, setNewest] = useState(true);

  const counts = useMemo(() => {
    const c: Record<string, number> = { all: data?.length ?? 0 };
    for (const x of data ?? []) c[x.status] = (c[x.status] ?? 0) + 1;
    return c;
  }, [data]);

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase().replace(/^#/, "");
    return (data ?? [])
      .filter((c) => filter === "all" || c.status === filter)
      .filter((c) => !q || String(c.id) === q || c.title.toLowerCase().includes(q))
      .sort((a, b) => (newest ? -1 : 1) * (Date.parse(a.created_at) - Date.parse(b.created_at)));
  }, [data, filter, query, newest]);

  const catName = (code: string | null) => categories.data?.find((c) => c.code === code)?.name ?? code ?? "";

  return (
    <div className="mx-auto max-w-6xl px-4 py-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <h1 className="text-3xl font-bold text-navy">{t("mine_title")}</h1>
        <Link to="/report" className="inline-flex h-11 items-center rounded-lg bg-primary px-5 font-semibold text-white hover:bg-primary-dark">{t("nav_report")}</Link>
      </div>

      {loading && <Spinner label={t("loading")} />}
      {error && <div className="mt-6"><ErrorNote message={error} onRetry={reload} retryLabel={t("retry")} /></div>}

      {data && data.length === 0 && (
        <div className="mt-8"><Empty title={t("mine_empty_t")} body={t("mine_empty_b")}
          action={<Link to="/report" className="font-semibold text-primary hover:underline">{t("nav_report")}</Link>} /></div>
      )}

      {data && data.length > 0 && (
        <>
          <div role="tablist" aria-label="Filter by status" className="mt-6 flex flex-wrap gap-2">
            {FILTERS.filter((f) => f === "all" || counts[f]).map((f) => (
              <button key={f} role="tab" aria-selected={filter === f} onClick={() => setFilter(f)}
                className={`rounded-full border px-3.5 py-1.5 font-medium ${filter === f ? "border-navy bg-navy text-white" : "border-line bg-white hover:border-primary"}`}>
                {f === "all" ? t("filter_all") : status(f)} <span className="tabular-nums opacity-70">{counts[f] ?? 0}</span>
              </button>
            ))}
          </div>
          <div className="mt-4 flex flex-wrap gap-3">
            <label className="relative min-w-60 flex-1">
              <span className="sr-only">{t("search")}</span>
              <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" aria-hidden />
              <input className={`${inputClass} pl-9`} placeholder={t("search")} value={query} onChange={(e) => setQuery(e.target.value)} />
            </label>
            <select aria-label="Sort" className={`${inputClass} w-auto`} value={newest ? "new" : "old"} onChange={(e) => setNewest(e.target.value === "new")}>
              <option value="new">{t("sort_new")}</option>
              <option value="old">{t("sort_old")}</option>
            </select>
          </div>

          <ul className="mt-5 divide-y divide-line rounded-[var(--radius-panel)] border border-line bg-white">
            {rows.map((c) => (
              <li key={c.id}>
                <Link to={`/my/${c.id}`} className="grid gap-2 px-5 py-4 hover:bg-page sm:grid-cols-[5rem_1fr_auto] sm:items-center">
                  <span className="font-bold tabular-nums text-navy">#{c.id}</span>
                  <span>
                    <span className="block font-semibold">{c.title}</span>
                    <span className="block text-sm text-muted">{catName(c.category_code)}, {c.department}, {fmtDate(c.created_at)}</span>
                  </span>
                  <span className="justify-self-start"><StatusBadge status={c.status} label={status(c.status)} /></span>
                </Link>
              </li>
            ))}
            {rows.length === 0 && <li className="px-5 py-8 text-center text-muted">—</li>}
          </ul>
        </>
      )}
    </div>
  );
}
