"""Extension 06: recurring hotspots and possible root causes.

Pure logic, no database. The router loads reports (live complaints and the
synthetic history) and passes them here.

Two different things look alike in the data:

* several people reporting ONE incident (a leak reported four times in two
  days, then repaired once) — that is not a recurring problem;
* the SAME problem coming BACK after a repair (a leak repaired in March,
  another in June, another in September) — that is a recurring hotspot and
  may point to an underlying cause.

Rules, per area (taluka + locality) and category:

1. Reports join the current incident while it is unrepaired and each report
   follows the previous one within ``same_incident_days``.
2. A report up to ``min_return_days`` after the repair still joins it ("reported
   again shortly after the repair"): it may be a stale report or a repair that
   did not hold, and it is too soon to call it a new incident.
3. Any later report starts a new incident. It is a *return after repair* when an
   earlier incident of the same category was repaired at least
   ``min_return_days`` before it began, or an incident of a physically related
   category (a pipeline leak and a pothole on the same road) was repaired within
   ``link_days`` before it began.

Only returns after repair make a hotspot "recurring". Everything returned here
is advisory: a person decides whether to inspect.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from statistics import median

SAME_INCIDENT_DAYS = 14
MIN_RETURN_DAYS = 7
LOOKBACK_DAYS = 365
LINK_DAYS = 120

# Related categories are judged together, so a road failing after a leak repair
# counts as the problem coming back. Anything not listed is its own group.
GROUPS: dict[str, set[str]] = {
    "water_and_road": {"C001", "C002", "C003", "C004", "C005"},
    "drainage": {"C008", "C027"},
    "street_lighting": {"C009", "C010"},
    "waste": {"C006", "C007"},
}
# Only things that get physically repaired can "come back after a repair". Service
# delays (certificates, ration shops, welfare) and safety reports are left out.
PHYSICAL = {"C001", "C002", "C003", "C004", "C005", "C006", "C007", "C008", "C009", "C010", "C011", "C012",
            "C016", "C020", "C021", "C023", "C027"}
WATER = {"C003", "C004", "C005"}
ROAD = {"C001", "C002"}
PIPE_LEAK = "C003"


def related(a: str, b: str) -> bool:
    """Can a failure in category ``a`` plausibly come back as ``b``?"""
    if a == b:
        return True
    if group_of(a) != group_of(b):
        return False
    if group_of(a) != "water_and_road":
        return True
    pair = {a, b}
    return pair <= WATER or pair <= ROAD or (PIPE_LEAK in pair and bool(pair & ROAD))


def group_of(category: str) -> str:
    for name, codes in GROUPS.items():
        if category in codes:
            return name
    return f"category_{category}"


@dataclass(frozen=True)
class Report:
    ref: str                      # "#42" for a live complaint, "GRV-00001" for history
    source: str                   # "live" or "history"
    category: str                 # official code (C003) where known
    category_name: str
    department: str               # official department code (D002) or "live:<id>"
    taluka: str
    locality: str
    reported_at: datetime
    repaired_at: datetime | None  # resolved/closed time; None if not repaired
    status: str
    pincode: str | None = None
    complaint_id: int | None = None

    @property
    def area(self) -> tuple[str, str]:
        return (" ".join(self.taluka.lower().split()), " ".join(self.locality.lower().split()))


@dataclass
class Incident:
    category: str
    reports: list[Report] = field(default_factory=list)
    repaired_at: datetime | None = None
    late_reports: int = 0                 # joined within min_return_days after the repair
    after_repair: bool = False
    same_category_return: bool = False   # an earlier incident of the SAME category was repaired before it
    follows: "Incident | None" = None
    open_before: bool = False             # an earlier incident was still unrepaired

    @property
    def start(self) -> datetime:
        return self.reports[0].reported_at

    @property
    def last(self) -> datetime:
        return self.reports[-1].reported_at


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _day(value: datetime | None) -> str | None:
    return value.date().isoformat() if value else None


def _nice(value: datetime) -> str:
    return f"{value.day} {value.strftime('%b %Y')}"


def build_incidents(reports: list[Report], *, same_incident_days: int = SAME_INCIDENT_DAYS,
                    min_return_days: int = MIN_RETURN_DAYS) -> list[Incident]:
    """Group one area's reports of ONE category into incidents (rules 1 and 2)."""
    incidents: list[Incident] = []
    gap = timedelta(days=same_incident_days)
    grace = timedelta(days=min_return_days)
    for report in sorted(reports, key=lambda r: (r.reported_at, r.ref)):
        current = incidents[-1] if incidents else None
        joins = False
        if current is not None:
            if current.repaired_at is None or report.reported_at < current.repaired_at:
                joins = report.reported_at - current.last <= gap
            else:
                joins = report.reported_at < current.repaired_at + grace
                if joins:
                    current.late_reports += 1
        if not joins:
            current = Incident(category=report.category)
            incidents.append(current)
        current.reports.append(report)
        if report.repaired_at is not None and (current.repaired_at is None or report.repaired_at < current.repaired_at):
            # The first recorded repair ends the incident, unless it came before a report
            # that already joined (then keep the later one so the order stays consistent).
            if report.repaired_at >= current.last:
                current.repaired_at = report.repaired_at
    return incidents


def _mark_returns(incidents: list[Incident], min_return_days: int, link_days: int = LINK_DAYS) -> None:
    """Rule 3 across a group of related categories."""
    grace, link = timedelta(days=min_return_days), timedelta(days=link_days)
    ordered = sorted(incidents, key=lambda i: i.start)
    for index, incident in enumerate(ordered):
        earlier = [e for e in ordered[:index] if related(e.category, incident.category)]
        repaired = [e for e in earlier if e.repaired_at is not None and e.repaired_at + grace <= incident.start
                    and (e.category == incident.category or incident.start - e.repaired_at <= link)]
        if repaired:
            incident.after_repair = True
            incident.follows = max(repaired, key=lambda e: e.repaired_at)
            incident.same_category_return = any(e.category == incident.category for e in repaired)
        incident.open_before = any(e.repaired_at is None or e.repaired_at > incident.start for e in earlier)


def _hypothesis(group: str, codes: set[str], names: dict[str, str]) -> dict:
    if group == "water_and_road":
        if codes & WATER and codes & ROAD:
            return {"cause": "A leaking water main under the road may be washing out the road base, so both the leak "
                             "repairs and the road repairs keep failing.",
                    "inspection": "Joint inspection by the water and road departments: leak and pressure test of the "
                                  "main under this road and a check of the road base before the next patch."}
        if "C005" in codes and codes & {"C003", "C004"}:
            return {"cause": "A damaged pipe may be letting dirty water into the supply here.",
                    "inspection": "Leak survey of this pipe section and water-quality sampling at nearby taps."}
        if codes & WATER:
            return {"cause": "An ageing or damaged pipe section; point repairs are not holding.",
                    "inspection": "Pressure and leak test of this pipe section; decide whether to replace it "
                                  "instead of patching it again."}
        return {"cause": "The road base or drainage under the surface may be failing, or a hidden leak is "
                         "softening it.",
                "inspection": "Check the road base, camber and side drains, and test for an underground leak "
                              "before patching again."}
    if group == "drainage":
        return {"cause": "The drain line may be silted, broken or too small for the area.",
                "inspection": "Inspect the drain line and its outfall (camera or manual), and desilt before the "
                              "monsoon."}
    if group == "category_C023":
        return {"cause": "The canal lining, a gate or a culvert here may be damaged, so the problem returns after "
                         "each local repair.",
                "inspection": "Walk the canal stretch: check lining, gates and culverts for seepage and damage."}
    if group == "street_lighting":
        return {"cause": "A faulty cable, junction box or overloaded feeder may be causing repeated failures.",
                "inspection": "Inspect cabling, junction boxes and feeder load on this stretch."}
    if group == "waste":
        return {"cause": "Collection here may not match the waste produced (route gap or too few bins).",
                "inspection": "Check route coverage and bin capacity at this spot; consider a fixed bin or an "
                              "extra pickup."}
    name = names.get(next(iter(codes)), "this problem")
    return {"cause": f"The rules have no specific cause for {name.lower()}.",
            "inspection": "Field inspection by the responsible department to find why the problem returns."}


def _confidence(returns: list[Incident], incidents: list[Incident], pincodes: set[str]) -> dict:
    factors: list[str] = []
    score = 0.3 + 0.2 * min(len(returns), 3)
    factors.append(f"{len(returns)} return(s) after repair")
    same = [i for i in returns if i.same_category_return]
    if returns and not same:
        score -= 0.15
        factors.append("returns only across related categories")
    elif same:
        score += 0.05
        factors.append("the same kind of problem came back")
    if len(pincodes) > 1:
        score -= 0.1
        factors.append("reports carry different PIN codes")
    if any(i.late_reports for i in incidents):
        factors.append("some reports came in just after a repair")
    score = round(max(0.05, min(score, 0.9)), 2)  # never claim certainty
    level = "high" if score >= 0.7 else "medium" if score >= 0.5 else "low"
    return {"score": score, "level": level, "factors": factors}


def _uncertainty(classification: str, returns: list[Incident], incidents: list[Incident],
                 reports: list[Report], pincodes: set[str], names: dict[str, str]) -> list[str]:
    notes = ["Location is matched by taluka and locality name only; the reports may concern different streets."]
    if len(pincodes) > 1:
        notes.append("Reports in this area carry different PIN codes: " + ", ".join(sorted(pincodes)) + ".")
    notes.append("A repair is inferred from the date a case was marked resolved or closed; the kind of repair "
                 "is not recorded.")
    if classification == "recurring":
        if len(returns) == 1:
            notes.append("There is only one return after a repair; it could be a coincidence.")
        cross = {(i.follows.category, i.category) for i in returns if i.follows and i.follows.category != i.category}
        for before, after in sorted(cross):
            notes.append(f"Linking {names.get(before, before).lower()} to {names.get(after, after).lower()} is a "
                         "hypothesis; citizens reported them as different problems.")
    if any(i.open_before and not i.after_repair for i in incidents[1:]):
        notes.append("Some incidents began while an earlier one was still unrepaired; those are not counted as "
                     "returns.")
    if any(i.late_reports for i in incidents):
        notes.append("Some reports arrived within a week of a repair. They are treated as late reports of the same "
                     "incident, but the repair may not have held.")
    history = sum(1 for r in reports if r.source == "history")
    if history:
        notes.append(f"{history} of {len(reports)} reports come from the synthetic history dataset (demo data).")
    notes.append("Categories come from the citizen's report and the classifier and may be wrong.")
    return notes


def _explanation(classification: str, incidents: list[Incident], returns: list[Incident]) -> str:
    reports = sum(len(i.reports) for i in incidents)
    if classification == "single_incident":
        only = incidents[0]
        span = f"between {_nice(only.start)} and {_nice(only.last)}" if only.last != only.start else f"on {_nice(only.start)}"
        repaired = f"before one repair on {_nice(only.repaired_at)}" if only.repaired_at else "with no repair yet"
        return (f"{reports} reports {span}, {repaired}: one incident reported several times, "
                "not a recurring problem.")
    if classification == "persistent_unrepaired":
        return (f"{len(incidents)} separate incidents, but none started after an earlier one was repaired: "
                "the problem has not been fixed rather than coming back.")
    gaps = [(i.start - i.follows.repaired_at).days for i in returns if i.follows]
    gap_text = ", ".join(str(g) for g in gaps)
    return (f"{len(incidents)} separate incidents ({reports} reports); {len(returns)} began after an earlier "
            f"one was repaired (days after the repair: {gap_text}). The problem returns after repairs.")


def _report_out(r: Report) -> dict:
    return {"ref": r.ref, "source": r.source, "complaint_id": r.complaint_id, "category": r.category,
            "reported_on": _day(r.reported_at), "repaired_on": _day(r.repaired_at), "status": r.status,
            "pincode": r.pincode}


def analyse_area(reports: list[Report], *, same_incident_days: int = SAME_INCIDENT_DAYS,
                 min_return_days: int = MIN_RETURN_DAYS, link_days: int = LINK_DAYS) -> dict | None:
    """Analyse one area and one group of related categories. None when there is nothing to show."""
    if not reports:
        return None
    names = {r.category: r.category_name for r in reports}
    by_category: dict[str, list[Report]] = defaultdict(list)
    for r in reports:
        by_category[r.category].append(r)
    incidents = [inc for cat_reports in by_category.values()
                 for inc in build_incidents(cat_reports, same_incident_days=same_incident_days,
                                            min_return_days=min_return_days)]
    _mark_returns(incidents, min_return_days, link_days)
    incidents.sort(key=lambda i: (i.start, i.category))
    returns = [i for i in incidents if i.after_repair]

    if returns:
        classification = "recurring"
    elif len(incidents) == 1:
        if len(incidents[0].reports) < 2:
            return None
        classification = "single_incident"
    else:
        classification = "persistent_unrepaired"

    number = {id(inc): n for n, inc in enumerate(incidents, start=1)}
    pincodes = {r.pincode for r in reports if r.pincode}
    group = group_of(reports[0].category)
    codes = {i.category for i in incidents}
    # The cause is judged only from what came back and the repairs it followed.
    chain = {i.category for i in returns} | {i.follows.category for i in returns if i.follows}
    departments = Counter(r.department for r in reports)
    first = reports[0]
    out_incidents = []
    for inc in incidents:
        note = None
        if inc.after_repair and inc.follows:
            days = (inc.start - inc.follows.repaired_at).days
            note = (f"Began {days} days after incident {number[id(inc.follows)]} was repaired "
                    f"({_nice(inc.follows.repaired_at)}).")
        elif inc.open_before:
            note = "Began while an earlier incident was still unrepaired."
        if inc.late_reports:
            note = (note + " " if note else "") + f"{inc.late_reports} report(s) came within {min_return_days} days after the repair."
        out_incidents.append({
            "number": number[id(inc)], "category": inc.category, "category_name": names[inc.category],
            "first_reported": _day(inc.start), "last_reported": _day(inc.last),
            "repaired_on": _day(inc.repaired_at), "report_count": len(inc.reports),
            "after_repair": inc.after_repair,
            "follows_incident": number[id(inc.follows)] if inc.follows else None,
            "days_after_repair": (inc.start - inc.follows.repaired_at).days if inc.follows else None,
            "note": note, "reports": [_report_out(r) for r in inc.reports],
        })
    gaps = [(i.start - i.follows.repaired_at).days for i in returns if i.follows]
    recurring = classification == "recurring"
    return {
        "key": f"{first.area[0]}|{first.area[1]}|{group}",
        "area": {"taluka": first.taluka.strip(), "locality": first.locality.strip(), "pincodes": sorted(pincodes)},
        "group": group,
        "classification": classification,
        "categories": [{"code": c, "name": names[c], "incidents": sum(1 for i in incidents if i.category == c)}
                       for c in sorted(codes)],
        "departments": [d for d, _ in departments.most_common()],
        "incidents": out_incidents,
        "incident_count": len(incidents),
        "report_count": len(reports),
        "returns_after_repair": len(returns),
        "median_days_to_return": int(median(gaps)) if gaps else None,
        "first_reported": _day(min(r.reported_at for r in reports)),
        "last_reported": _day(max(r.reported_at for r in reports)),
        "explanation": _explanation(classification, incidents, returns),
        "hypothesis": _hypothesis(group, chain, names) if recurring else None,
        "confidence": _confidence(returns, incidents, pincodes) if recurring else None,
        "uncertainty": _uncertainty(classification, returns, incidents, reports, pincodes, names),
        "cases": [r.ref for r in sorted(reports, key=lambda r: r.reported_at)],
    }


def find_hotspots(reports: list[Report], *, as_of: datetime | None = None, lookback_days: int = LOOKBACK_DAYS,
                  same_incident_days: int = SAME_INCIDENT_DAYS, min_return_days: int = MIN_RETURN_DAYS,
                  link_days: int = LINK_DAYS, include: tuple[str, ...] = ("recurring",)) -> list[dict]:
    """All areas, newest view at ``as_of`` (a simulated clock): nothing after it is seen."""
    as_of = _utc(as_of or datetime.now(timezone.utc))
    start = as_of - timedelta(days=lookback_days)
    groups: dict[tuple, list[Report]] = defaultdict(list)
    for r in reports:
        reported = _utc(r.reported_at)
        if r.category not in PHYSICAL or not (start <= reported <= as_of):
            continue
        repaired = _utc(r.repaired_at) if r.repaired_at else None
        if repaired and repaired > as_of:
            repaired = None  # not repaired yet at the simulated time
        visible = Report(**{**r.__dict__, "reported_at": reported, "repaired_at": repaired})
        groups[(*visible.area, group_of(visible.category))].append(visible)

    found = []
    for area_reports in groups.values():
        result = analyse_area(area_reports, same_incident_days=same_incident_days,
                              min_return_days=min_return_days, link_days=link_days)
        if result and result["classification"] in include:
            found.append(result)
    rank = {"recurring": 0, "persistent_unrepaired": 1, "single_incident": 2}
    found.sort(key=lambda h: (rank[h["classification"]], -(h["confidence"] or {}).get("score", 0),
                              -h["returns_after_repair"], -h["report_count"], h["key"]))
    return found
