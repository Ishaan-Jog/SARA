import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Activity, LocateFixed, MapPin, TrendingUp } from "lucide-react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import type { Hotspot, HotspotClass, MapPlace } from "../lib/types";
import { api } from "../lib/api";
import { useLoad } from "./ui";
import { DISTRICT_CENTRE, placeFor } from "../lib/nandedPlaces";

/**
 * Grievance impact map (admins only; mounted on the hotspots page).
 *
 * A real map of Nanded district with a heat layer weighted by reports, and one pin
 * per hotspot. SARA stores taluka and locality names, not GPS points, so pins sit at
 * approximate taluka-level positions (see lib/nandedPlaces). No address is geocoded.
 */

const KIND: Record<HotspotClass, { label: string; colour: string; weight: number }> = {
  recurring: { label: "Returns after repair", colour: "#dc2626", weight: 1 },
  persistent_unrepaired: { label: "Repeats, not repaired", colour: "#d97706", weight: 0.75 },
  single_incident: { label: "One incident, many reports", colour: "#0d9488", weight: 0.45 },
};
const ORDER: HotspotClass[] = ["recurring", "persistent_unrepaired", "single_incident"];
// OpenStreetMap's standard tiles: no API key needed. Darkened with a CSS filter (index.css).
const TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const ATTRIBUTION = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

type HeatLayer = L.Layer & { setLatLngs: (points: [number, number, number][]) => void };

function pinIcon(kind: HotspotClass, count: number, active: boolean) {
  const { colour } = KIND[kind];
  const size = active ? 38 : 30;
  return L.divIcon({
    className: "",
    iconSize: [size, size],
    iconAnchor: [size / 2, size / 2],
    html: `<span style="display:flex;align-items:center;justify-content:center;width:${size}px;height:${size}px;border-radius:9999px;
      background:${colour};color:#fff;font:600 ${active ? 14 : 12}px/1 system-ui,sans-serif;border:2px solid ${active ? "#fff" : "rgba(255,255,255,.75)"};
      box-shadow:0 0 0 ${active ? 6 : 3}px ${colour}55,0 2px 6px rgba(0,0,0,.5)">${count}</span>`,
  });
}

export function ImpactMap() {
  // Its own data, independent of the page filters: every hotspot kind, and every
  // complaint counted per place (live complaints plus synthetic history).
  const hotspotData = useLoad(() => api.hotspots({ lookback_days: 365, include_single: true, include_unrepaired: true, include_history: true }), []);
  const placeData = useLoad(() => api.mapPoints(true), []);
  const hotspots: Hotspot[] = hotspotData.data?.hotspots ?? [];
  const places: MapPlace[] = placeData.data?.places ?? [];
  const [showPlaces, setShowPlaces] = useState(true);
  const [selectedPlace, setSelectedPlace] = useState<MapPlace | null>(null);
  const placeLayer = useRef<L.LayerGroup | null>(null);
  const [shown, setShown] = useState<Record<HotspotClass, boolean>>({ recurring: true, persistent_unrepaired: true, single_incident: true });
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const mapEl = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const heat = useRef<HeatLayer | null>(null);
  const pins = useRef<L.LayerGroup | null>(null);

  const ranked = useMemo(() => [...hotspots].sort((a, b) =>
    ORDER.indexOf(a.classification) - ORDER.indexOf(b.classification)
    || b.returns_after_repair - a.returns_after_repair || b.report_count - a.report_count), [hotspots]);
  const visible = ranked.filter((h) => shown[h.classification]);
  const placed = useMemo(() => new Map(ranked.map((h) => [h.key, placeFor(h.area.taluka, h.area.locality)])), [ranked]);
  const selected = visible.find((h) => h.key === selectedKey) ?? visible[0] ?? null;
  const counts = ORDER.map((k) => ({ k, n: ranked.filter((h) => h.classification === k).length }));
  const unknown = ranked.filter((h) => !placed.get(h.key)?.known).length;
  const placePos = useMemo(() => places.map((p) => ({ p, ...placeFor(p.taluka, p.locality) })), [places]);
  const totalComplaints = places.reduce((n, p) => n + p.total, 0);
  const mapErrors = [
    hotspotData.error && `Hotspots: ${hotspotData.error}`,
    placeData.error && `Complaint counts: ${placeData.error}`,
  ].filter((error): error is string => Boolean(error));

  function showAllAreas() {
    const points = [
      ...visible.map((h) => placed.get(h.key)!.at),
      ...(showPlaces ? placePos.map(({ at }) => at) : []),
    ];
    if (points.length) map.current?.fitBounds(L.latLngBounds(points).pad(0.35), { maxZoom: 11 });
  }

  // Create the map once.
  useEffect(() => {
    if (!mapEl.current || map.current) return;
    const m = L.map(mapEl.current, { zoomControl: true, attributionControl: true, scrollWheelZoom: false })
      .setView(DISTRICT_CENTRE, 9);
    L.tileLayer(TILES, { attribution: ATTRIBUTION, maxZoom: 18, className: "sara-dark-tiles" }).addTo(m);
    placeLayer.current = L.layerGroup().addTo(m);
    pins.current = L.layerGroup().addTo(m);
    map.current = m;
    let cancelled = false;
    // leaflet.heat is a classic plugin that extends the global L.
    (window as unknown as { L: typeof L }).L = L;
    import("leaflet.heat").then(() => {
      if (cancelled) return;
      const make = (L as unknown as { heatLayer: (p: [number, number, number][], o: object) => HeatLayer }).heatLayer;
      heat.current = make([], {
        radius: 48, blur: 36, maxZoom: 11, minOpacity: 0.4,
        gradient: { 0.2: "#1d4ed8", 0.4: "#06b6d4", 0.6: "#facc15", 0.8: "#f97316", 1: "#dc2626" },
      }).addTo(m);
      setTick((t) => t + 1);
    });
    return () => { cancelled = true; m.remove(); map.current = null; heat.current = null; pins.current = null; placeLayer.current = null; };
  }, []);
  const [tick, setTick] = useState(0);

  // Redraw heat and pins when the data, filters or selection change.
  useEffect(() => {
    const m = map.current;
    if (!m || !pins.current) return;
    const max = Math.max(1, ...visible.map((h) => h.report_count));
    const maxPlace = Math.max(1, ...places.map((p) => p.total));
    heat.current?.setLatLngs([
      ...(showPlaces ? placePos.map(({ p, at }) => [at[0], at[1], Math.min(1, 0.15 + 0.6 * (p.total / maxPlace))] as [number, number, number]) : []),
      ...visible.map((h) => {
        const at = placed.get(h.key)!.at;
        return [at[0], at[1], Math.min(1, 0.35 + (h.report_count / max) * KIND[h.classification].weight)] as [number, number, number];
      }),
    ]);
    placeLayer.current?.clearLayers();
    if (showPlaces && placeLayer.current) {
      for (const { p, at } of placePos) {
        const dot = L.circleMarker(at, { radius: 3 + Math.min(9, Math.sqrt(p.total) * 1.6), color: "#38bdf8", weight: 1,
          fillColor: "#38bdf8", fillOpacity: 0.35 });
        dot.bindTooltip(`${p.locality}, ${p.taluka}: ${p.total} complaint(s), ${p.open} open`);
        dot.on("click", () => { setSelectedPlace(p); setSelectedKey(null); });
        dot.addTo(placeLayer.current);
      }
    }
    pins.current.clearLayers();
    for (const h of visible) {
      const at = placed.get(h.key)!.at;
      const marker = L.marker(at, { icon: pinIcon(h.classification, h.report_count, h.key === selected?.key), keyboard: true,
        title: `${h.area.locality}, ${h.area.taluka}: ${h.report_count} reports` });
      marker.on("click", () => { setSelectedKey(h.key); setSelectedPlace(null); });
      marker.addTo(pins.current);
    }
    const all = [...visible.map((h) => placed.get(h.key)!.at), ...(showPlaces ? placePos.map((x) => x.at) : [])];
    if (all.length) {
      const bounds = L.latLngBounds(all);
      if (!selectedKey) m.fitBounds(bounds.pad(0.35), { maxZoom: 11 });
    }
  }, [visible, placed, selected?.key, selectedKey, tick, showPlaces, placePos, places]);

  function focus(h: Hotspot) {
    setSelectedKey(h.key);
    setSelectedPlace(null);
    map.current?.flyTo(placed.get(h.key)!.at, 11, { duration: 0.6 });
  }

  return (
    <section className="overflow-hidden rounded-[var(--radius-panel)] border border-line bg-white">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-3">
        <h2 className="flex items-center gap-2 text-lg font-semibold text-navy"><MapPin className="size-4.5 text-primary" aria-hidden />Grievance impact map</h2>
        <span className="text-sm text-muted">{totalComplaints} complaints in {places.length} places · {ranked.length} hotspots · Nanded district</span>
      </header>

      {mapErrors.length > 0 && (
        <p role="alert" className="px-5 pt-3 text-sm text-critical-dark">
          Could not load map data: {mapErrors.join("; ")}
        </p>
      )}
      {/* The map box is always rendered so Leaflet can attach to it on first paint. */}
      {(
        <div className="grid lg:grid-cols-[17rem_1fr]">
          <aside className="space-y-5 border-b border-line bg-[#0f1b2d] p-4 text-sm text-slate-200 lg:border-b-0 lg:border-r">
            <div>
              <h3 className="mb-2 text-xs font-semibold tracking-wide text-slate-400">All complaints</h3>
              <label className="flex cursor-pointer items-center gap-2 rounded-md bg-white/5 px-2.5 py-2 hover:bg-white/10">
                <input type="checkbox" className="size-4 accent-sky-500" checked={showPlaces} onChange={(e) => setShowPlaces(e.target.checked)} />
                <span className="size-2.5 rounded-full bg-sky-400" aria-hidden />
                <span className="flex-1">Every complaint, by place</span>
                <span className="rounded-full border border-white/20 px-2 text-xs tabular-nums">{totalComplaints}</span>
              </label>
            </div>
            <div>
              <h3 className="mb-2 text-xs font-semibold tracking-wide text-slate-400">Hotspot patterns</h3>
              <ul className="space-y-1.5">
                {counts.map(({ k, n }) => (
                  <li key={k}>
                    <label className="flex cursor-pointer items-center gap-2 rounded-md bg-white/5 px-2.5 py-2 hover:bg-white/10">
                      <input type="checkbox" className="size-4 accent-sky-500" checked={shown[k]}
                        onChange={(e) => setShown((s) => ({ ...s, [k]: e.target.checked }))} />
                      <span className="size-2.5 rounded-full" style={{ background: KIND[k].colour }} aria-hidden />
                      <span className="flex-1">{KIND[k].label}</span>
                      <span className="rounded-full border border-white/20 px-2 text-xs tabular-nums">{n}</span>
                    </label>
                  </li>
                ))}
              </ul>
            </div>
            <div>
              <h3 className="mb-2 text-xs font-semibold tracking-wide text-slate-400">Heat (reports and severity)</h3>
              <div className="h-2.5 rounded-full" style={{ background: "linear-gradient(90deg,#1d4ed8,#06b6d4,#facc15,#f97316,#dc2626)" }} aria-hidden />
              <div className="mt-1 flex justify-between text-xs text-slate-400"><span>Low</span><span>Medium</span><span>High</span></div>
            </div>
            <div>
              <h3 className="mb-2 text-xs font-semibold tracking-wide text-slate-400">Areas by impact</h3>
              <ol className="max-h-56 space-y-1 overflow-y-auto pr-1">
                {visible.map((h) => (
                  <li key={h.key}>
                    <button type="button" onClick={() => focus(h)} aria-pressed={selected?.key === h.key}
                      className={`flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left hover:bg-white/10 ${selected?.key === h.key ? "bg-white/15" : ""}`}>
                      <span className="size-2 shrink-0 rounded-full" style={{ background: KIND[h.classification].colour }} aria-hidden />
                      <span className="min-w-0 flex-1 truncate">{h.area.locality}<span className="text-slate-400">, {h.area.taluka}</span></span>
                      <span className="tabular-nums text-slate-300">{h.report_count}</span>
                    </button>
                  </li>
                ))}
              </ol>
            </div>
          </aside>

          <div className="relative">
            <div ref={mapEl} className="h-[34rem] w-full" style={{ background: "#0b1220" }} role="region" aria-label="Map of grievance hotspots in Nanded district" />
            {(hotspotData.loading || placeData.loading) && (
              <p className="absolute left-1/2 top-3 z-[500] -translate-x-1/2 rounded-md bg-[#0f1b2d]/90 px-3 py-1.5 text-sm text-slate-200">Loading the map…</p>
            )}
            <button type="button" onClick={showAllAreas}
              className="absolute right-3 top-3 z-[500] rounded-md p-2 shadow" style={{ background: "#ffffff", color: "#0f1b2d" }} aria-label="Show all areas" title="Show all areas">
              <LocateFixed className="size-4" aria-hidden />
            </button>
            {selectedPlace && (
              <div className="absolute bottom-3 left-3 z-[500] w-[min(22rem,calc(100%-1.5rem))] rounded-lg border border-white/10 bg-[#0f1b2d]/95 p-4 text-sm text-slate-200 shadow-xl" aria-live="polite">
                <p className="text-xs font-semibold tracking-wide text-sky-400">Complaints in this place</p>
                <h3 className="text-base font-semibold text-white">{selectedPlace.locality}, {selectedPlace.taluka}</h3>
                <dl className="mt-3 grid grid-cols-3 gap-2 text-center">
                  <div className="rounded bg-white/5 p-2"><dt className="text-xs text-slate-400">Total</dt><dd className="text-lg font-semibold tabular-nums text-white">{selectedPlace.total}</dd></div>
                  <div className="rounded bg-white/5 p-2"><dt className="text-xs text-slate-400">Open</dt><dd className="text-lg font-semibold tabular-nums text-white">{selectedPlace.open}</dd></div>
                  <div className="rounded bg-white/5 p-2"><dt className="text-xs text-slate-400">Live</dt><dd className="text-lg font-semibold tabular-nums text-white">{selectedPlace.live}</dd></div>
                </dl>
                {selectedPlace.categories.length > 0 && <p className="mt-2 text-slate-300">{selectedPlace.categories.map((c) => `${c.name} (${c.count})`).join(" · ")}</p>}
                <button type="button" className="mt-3 text-xs text-slate-400 underline" onClick={() => setSelectedPlace(null)}>Close</button>
              </div>
            )}
            {selected && !selectedPlace && (
              <div className="absolute bottom-3 left-3 z-[500] w-[min(22rem,calc(100%-1.5rem))] rounded-lg border border-white/10 bg-[#0f1b2d]/95 p-4 text-sm text-slate-200 shadow-xl" aria-live="polite">
                <div className="flex items-start gap-3">
                  <span className="mt-1 size-3 shrink-0 rounded-full" style={{ background: KIND[selected.classification].colour }} aria-hidden />
                  <div className="min-w-0">
                    <p className="text-xs font-semibold tracking-wide" style={{ color: KIND[selected.classification].colour }}>{KIND[selected.classification].label}</p>
                    <h3 className="text-base font-semibold text-white">{selected.area.locality}, {selected.area.taluka}</h3>
                    <p className="mt-1 text-slate-300">{selected.categories.map((c) => c.name).slice(0, 3).join(" · ")}</p>
                  </div>
                </div>
                <dl className="mt-3 grid grid-cols-3 gap-2 text-center">
                  <div className="rounded bg-white/5 p-2"><dt className="text-xs text-slate-400">Reports</dt><dd className="text-lg font-semibold tabular-nums text-white">{selected.report_count}</dd></div>
                  <div className="rounded bg-white/5 p-2"><dt className="text-xs text-slate-400">Incidents</dt><dd className="text-lg font-semibold tabular-nums text-white">{selected.incident_count}</dd></div>
                  <div className="rounded bg-white/5 p-2"><dt className="text-xs text-slate-400">Returned</dt><dd className="text-lg font-semibold tabular-nums text-white">{selected.returns_after_repair}</dd></div>
                </dl>
                {selected.hypothesis && (
                  <p className="mt-2 flex gap-2 text-slate-300"><TrendingUp className="mt-0.5 size-4 shrink-0" aria-hidden /><span>Possible cause: {selected.hypothesis.cause}</span></p>
                )}
                <div className="mt-3 flex items-center justify-between gap-2">
                  <span className="text-xs text-slate-400">Confidence: {selected.confidence ? `${Math.round(selected.confidence.score * 100)}%` : "not scored"}</span>
                  <Link className="rounded-md bg-sky-600 px-3 py-1.5 text-sm font-semibold text-white hover:bg-sky-500"
                    to={`/staff/hotspots?taluka=${encodeURIComponent(selected.area.taluka)}&locality=${encodeURIComponent(selected.area.locality)}`}>View area cases</Link>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      <p className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line px-5 py-2.5 text-xs text-muted">
        <span className="flex items-center gap-1.5"><Activity className="size-3.5" aria-hidden />Advisory only: an officer reviews before any inspection.</span>
        <span>Positions are approximate (taluka centre plus a fixed offset per locality); SARA stores place names, not GPS.</span>
        {unknown > 0 && <span>{unknown} area(s) with an unrecognised taluka are shown at the district centre.</span>}
      </p>
    </section>
  );
}
