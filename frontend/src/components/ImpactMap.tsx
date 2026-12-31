import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Activity, MapPin, TrendingUp } from "lucide-react";
import type { Hotspot } from "../lib/types";

type ImpactMapProps = {
  hotspots: Hotspot[];
};

/**
 * A locality-level impact visualization (admins only; mounted on the hotspots page).
 *
 * SARA currently stores locality/taluka labels, not verified coordinates.
 * This intentionally avoids plotting invented positions or exposing citizen
 * addresses. Tile position is for comparison only, not geographic navigation.
 */
export function ImpactMap({ hotspots }: ImpactMapProps) {
  const [selectedKey, setSelectedKey] = useState<string | null>(null);

  const ranked = useMemo(() => {
    return [...hotspots].sort((a, b) => {
      const classWeight = (h: Hotspot) =>
        h.classification === "recurring" ? 3 :
        h.classification === "persistent_unrepaired" ? 2 : 1;
      return (
        classWeight(b) - classWeight(a) ||
        b.returns_after_repair - a.returns_after_repair ||
        b.report_count - a.report_count
      );
    });
  }, [hotspots]);

  const selected = ranked.find((h) => h.key === selectedKey) ?? ranked[0] ?? null;
  const maxReports = Math.max(1, ...ranked.map((h) => h.report_count));

  if (hotspots.length === 0) {
    return (
      <section className="rounded-[var(--radius-panel)] border border-line bg-white p-5">
        <h2 className="flex items-center gap-2 font-semibold text-navy">
          <MapPin className="size-4 text-primary" aria-hidden />
          Grievance impact map
        </h2>
        <p className="mt-2 text-sm text-muted">
          No locality-level impact data is available for the selected filters.
          Try a longer look-back period or include synthetic history.
        </p>
      </section>
    );
  }

  return (
    <section className="rounded-[var(--radius-panel)] border border-line bg-white p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-lg font-semibold text-navy">
            <MapPin className="size-4.5 text-primary" aria-hidden />
            Grievance impact map
          </h2>
          <p className="mt-1 max-w-3xl text-sm text-muted">
            Locality-level view of recurring and unresolved public-service issues.
            Larger tiles indicate more reports; colour indicates the pattern type.
          </p>
        </div>
        <span className="rounded-full bg-page px-3 py-1 text-xs font-medium text-muted">
          {ranked.length} {ranked.length === 1 ? "locality" : "localities"}
        </span>
      </div>

      <div className="mt-3 flex flex-wrap gap-x-4 gap-y-2 text-xs text-muted" aria-label="Map legend">
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2.5 rounded-full bg-critical" /> Returns after repair
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2.5 rounded-full bg-saffron" /> Repeats, not repaired
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2.5 rounded-full bg-teal" /> One incident, many reports
        </span>
      </div>

      <p className="mt-3 rounded-md border border-line bg-page px-3 py-2 text-xs text-muted">
        Schematic locality map — tile placement is not geographic. SARA currently
        matches areas by taluka and locality name; no street coordinates are inferred.
      </p>

      <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-3" role="group" aria-label="Select a locality">
        {ranked.map((h) => {
          const active = selected?.key === h.key;
          const recurring = h.classification === "recurring";
          const unrepaired = h.classification === "persistent_unrepaired";
          const tone = recurring ? "bg-critical" : unrepaired ? "bg-saffron" : "bg-teal";
          const tileTone = recurring
            ? "border-critical/40 bg-critical/5"
            : unrepaired
              ? "border-saffron/50 bg-saffron/10"
              : "border-teal/40 bg-teal/5";
          const label = recurring
            ? "Returns after repair"
            : unrepaired
              ? "Repeats, not repaired"
              : "One incident, many reports";
          const intensity = Math.max(12, Math.round((h.report_count / maxReports) * 100));

          return (
            <button
              key={h.key}
              type="button"
              onClick={() => setSelectedKey(h.key)}
              aria-pressed={active}
              className={`min-w-0 rounded-lg border p-3 text-left transition hover:-translate-y-0.5 hover:shadow-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary ${tileTone} ${active ? "ring-2 ring-primary ring-offset-2" : ""}`}
            >
              <div className="flex items-start justify-between gap-2">
                <span className="min-w-0 font-semibold text-navy">
                  {h.area.locality}
                  <span className="block text-xs font-normal text-muted">{h.area.taluka}</span>
                </span>
                <span className={`shrink-0 rounded-full px-2 py-0.5 text-[11px] font-semibold ${recurring ? "bg-critical/10 text-critical-dark" : unrepaired ? "bg-saffron/20 text-ink" : "bg-teal/10 text-teal"}`}>
                  {label}
                </span>
              </div>
              <div className="mt-3 flex items-end justify-between gap-3">
                <div>
                  <span className="block text-2xl font-bold tabular-nums text-navy">{h.report_count}</span>
                  <span className="text-xs text-muted">reports</span>
                </div>
                <div className="text-right text-sm">
                  <span className="block font-semibold tabular-nums text-navy">{h.incident_count}</span>
                  <span className="text-xs text-muted">incidents</span>
                </div>
                <div className="text-right text-sm">
                  <span className="block font-semibold tabular-nums text-navy">{h.returns_after_repair}</span>
                  <span className="text-xs text-muted">returns</span>
                </div>
              </div>
              <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-white/80" aria-label={`${intensity}% relative report volume`}>
                <div className={`h-full rounded-full ${tone}`} style={{ width: `${intensity}%` }} />
              </div>
              <span className="mt-2 block text-xs text-muted">
                {h.categories.map((c) => c.name).slice(0, 2).join(" · ") || "No category label"}
                {h.categories.length > 2 ? ` +${h.categories.length - 2} more` : ""}
              </span>
            </button>
          );
        })}
      </div>

      {selected && (
        <div className="mt-4 rounded-lg border border-line bg-page p-4" aria-live="polite">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-muted">Selected impact area</p>
              <h3 className="mt-1 text-lg font-bold text-navy">
                {selected.area.locality}, {selected.area.taluka}
              </h3>
              <p className="mt-1 text-sm text-muted">{selected.explanation}</p>
            </div>
            <Link
              className="inline-flex items-center gap-1 rounded-md bg-primary px-3 py-2 text-sm font-semibold text-white hover:opacity-90"
              to={`/staff/hotspots?taluka=${encodeURIComponent(selected.area.taluka)}&locality=${encodeURIComponent(selected.area.locality)}`}
            >
              View area cases
            </Link>
          </div>
          <div className="mt-3 grid gap-3 sm:grid-cols-3">
            <div className="rounded-md bg-white p-3">
              <p className="text-xs text-muted">Reports</p>
              <p className="mt-1 text-xl font-bold tabular-nums text-navy">{selected.report_count}</p>
            </div>
            <div className="rounded-md bg-white p-3">
              <p className="text-xs text-muted">Returns after repair</p>
              <p className="mt-1 text-xl font-bold tabular-nums text-navy">{selected.returns_after_repair}</p>
            </div>
            <div className="rounded-md bg-white p-3">
              <p className="text-xs text-muted">Confidence</p>
              <p className="mt-1 text-xl font-bold tabular-nums text-navy">
                {selected.confidence ? `${Math.round(selected.confidence.score * 100)}%` : "Not scored"}
              </p>
            </div>
          </div>
          {selected.hypothesis && (
            <p className="mt-3 flex items-start gap-2 text-sm text-muted">
              <TrendingUp className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden />
              <span><strong className="text-ink">Possible cause:</strong> {selected.hypothesis.cause}</span>
            </p>
          )}
          <p className="mt-2 flex items-center gap-1.5 text-xs text-muted">
            <Activity className="size-3.5" aria-hidden />
            Advisory prioritisation only — an officer must review before any inspection is initiated.
          </p>
        </div>
      )}
    </section>
  );
}
