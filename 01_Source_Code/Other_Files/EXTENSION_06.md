# Extension 06 · Recurring hotspots and possible root causes

SARA looks for problems that **come back to the same place after a repair**, and keeps them apart from **several people reporting one incident**. For each recurring pattern it cites the case IDs, dates and place, suggests a possible cause, says what could make that wrong, and proposes a preventive inspection. An officer of the responsible department approves or rejects it. Nothing changes a complaint by itself.

## How incidents are told apart

Reports are grouped by place (taluka + locality) and category, oldest first ([app/ai/hotspots.py](app/ai/hotspots.py)):

| Rule | Meaning |
|---|---|
| A report joins the current incident while it is unrepaired and comes within **14 days** of the previous report | Four people reporting one leak over two days = one incident |
| A report within **7 days after** the repair still joins it, marked as a late report | Possibly a stale report, possibly a repair that did not hold; too soon to call it new |
| Any later report starts a new incident | |
| A new incident is a **return after repair** when an earlier incident of the same category was repaired at least 7 days before it began | Leaks in March, June and September, each repaired = 2 returns |
| A physically related category also counts if it starts within **120 days** of the repair | A pipeline leak (C003), then a pothole (C001/C002) on the same road |

Result per place:

- **Returns after repair** (`recurring`): at least one return. Gets a possible cause, a confidence and an inspection proposal.
- **One incident, many reports** (`single_incident`): one incident with several reports. Not a recurring problem.
- **Repeats, never repaired** (`persistent_unrepaired`): several incidents, none after a repair. The problem was not fixed, rather than coming back.

Repaired = the complaint is Resolved or Closed (live) or has a resolution date (history). Only categories that get physically repaired are analysed (roads, water, sanitation, drainage, lighting, public facilities, canals, flooding); service delays and safety reports are not.

## Possible causes (rules, not a model)

| What came back | Possible cause | Proposed inspection |
|---|---|---|
| Leaks and road damage together | A leaking main under the road washing out the road base | Joint water and road inspection: leak and pressure test, check the road base |
| Leaks or irregular supply | An ageing or damaged pipe section; point repairs not holding | Pressure and leak test; consider replacing the section |
| Leak plus water-quality complaints | A damaged pipe letting dirty water in | Leak survey and water sampling |
| Road damage only | Failing road base or drainage, or a hidden leak | Check base, camber and side drains; test for leaks |
| Drainage or local flooding | Silted, broken or undersized drain | Inspect the line and outfall; desilt before the monsoon |
| Street lights | Faulty cable, junction box or feeder | Inspect cabling and feeder load |
| Waste | Collection does not match waste produced | Check route coverage and bin capacity |

The cause is judged only from the incidents that came back and the repairs they followed, not from everything ever reported in the area.

**Confidence** starts at 0.30 and adds 0.20 per return (up to three); +0.05 when the same kind of problem came back; −0.15 when the only link is between related categories; −0.10 when the reports carry different PIN codes. It is capped at 0.90 and shown with its reasons. **Uncertainty** is always listed: the place is matched by name only, the kind of repair is not recorded, one return can be coincidence, links between categories are hypotheses, some reports come from synthetic history, and categories can be misclassified.

## Privacy

Restricted complaints and history rows flagged sensitive or identity-hiding are left out. Results and stored proposals hold case IDs, dates, places and category codes, never complaint text or citizen details. Officers see hotspots and proposals that involve their own department; admins see all.

## API

- `GET /hotspots` (staff): `lookback_days` (30–1095, default 365), `as_of` (simulated clock: nothing after it is seen, and repairs after it count as not done yet), `include_single`, `include_unrepaired`, `include_history`, `taluka`, `locality`.
- `GET /complaints/{id}/hotspot` (staff, same visibility as the case): the pattern this case belongs to.
- `POST /hotspots/scan` (admin): `{as_of?, lookback_days?, min_confidence = 0.5}`. Creates one proposal per recurring hotspot. Runs once per trigger: the same evidence never creates a second proposal, an open proposal is updated when the evidence, confidence or cause changes, and a decided one is followed by a new proposal only when new incidents appear. Writes a `hotspot-agent` AI audit entry on the newest live case.
- `GET /hotspots/inspections?status=proposed|approved|rejected` (staff; officers see their department's).
- `POST /hotspots/inspections/{id}/decision` (`approve`/`reject` and a note of at least 5 characters): the department asked to inspect, or an admin; only once. Approval adds an audit line and a `preventive_inspection_approved` notice to the department queue.

Table `hotspot_inspections` ([sql/013_hotspot_inspections.sql](sql/013_hotspot_inspections.sql)). Existing volumes: `docker compose --env-file .env.docker exec db sh /bootstrap/migrate.sh`.

## Demo check (about 3 minutes)

1. After `catalog_sync` (and `history_ingest` if you want the history patterns), add the demo cases:
   `docker compose --env-file .env.docker exec api python scripts/hotspot_demo.py` (rebuild the api image first so it has the script). Safe to re-run.
2. Sign in as a Water Supply Department officer → **Recurring hotspots** → tick **One incident reported many times**.
   - **Station Road, Nanded**: "4 reports between … before one repair … one incident reported several times, not a recurring problem." One bar on the timeline, four report dots.
   - **Gandhi Chowk, Nanded**: "4 separate incidents; 3 began after an earlier one was repaired (days after the repair: 96, 92, 89)". Possible cause: ageing or damaged pipe section. Open **Cases, dates and uncertainty** for case IDs, dates and the uncertainty list.
   - **Gurudwara Road, Nanded**: leak, pothole a month after the repair, leak again: "a leaking water main under the road".
3. Open the newest Gandhi Chowk case: the case view says "This place is a recurring hotspot" with a link to the pattern.
4. As an admin, press **Propose inspections**. Press it again: "0 new … unchanged".
5. As the water officer, approve the Gandhi Chowk inspection with a note. A power officer does not see it.
6. Optional: set **As of** to a date before the second leak; Gandhi Chowk disappears because the problem had not come back yet.

## Limits

Places are matched by taluka and locality name; complaints have no coordinates, so two streets in one locality look like one place, and spelling differences split one place in two. The type of repair is not recorded, so "repaired" means "marked resolved". The thresholds (14, 7 and 120 days) are starting values for the demo and should be tuned on real data. The cause table is a short list of common civil-works patterns, not an engineering diagnosis; it tells an officer where to look.
