"""Extension 06 demo data: one leak reported several times vs leaks months apart.

Adds backdated complaints to the DEVELOPMENT database so the Recurring hotspots
page has the demo check to show. Run after catalog_sync:

    docker compose --env-file .env.docker exec api python scripts/hotspot_demo.py

Safe to re-run: places that already have demo complaints are skipped. All
complaints are titled "[demo] ..." and belong to the user "hotspot_demo_citizen",
which cannot sign in.

* Station Road, Nanded: four reports of ONE leak within two days, one repair.
  Expected: "One incident, many reports", not recurring.
* Gandhi Chowk, Nanded: leaks about three months apart, each repaired, and a
  new one open now. Expected: "Returns after repair", pipe hypothesis.
* Gurudwara Road, Nanded: a leak, a pothole a month after its repair, then a
  leak again. Expected: recurring, "water main under the road" hypothesis.
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import text
from app.services import _next_registration_number  # noqa: E402

from app.database import SessionLocal, engine  # noqa: E402

TALUKA, PIN = "Nanded", "431601"
USER = "hotspot_demo_citizen"

# (locality, category, days ago reported, days ago repaired or None, title)
SCENARIOS = {
    "Station Road": [
        ("C003", 200.0, 197, "Water leaking from pipeline near the bus stop"),
        ("C003", 199.6, 197, "Pipeline burst, water flowing on Station Road"),
        ("C003", 199.0, 197, "Leak near Station Road bus stop since yesterday"),
        ("C003", 198.2, 197, "Water wasted from broken pipe near bus stop"),
    ],
    "Gandhi Chowk": [
        ("C003", 290, 286, "Pipeline leaking at Gandhi Chowk"),
        ("C003", 190, 187, "Water pipe leaking again at Gandhi Chowk"),
        ("C003", 95, 92, "Leak at Gandhi Chowk junction"),
        ("C003", 3, None, "Pipeline leaking at Gandhi Chowk once more"),
    ],
    "Gurudwara Road": [
        ("C003", 240, 236, "Water main leaking on Gurudwara Road"),
        ("C001", 205, 200, "Road caved in near the earlier leak repair"),
        ("C003", 150, 146, "Leak again on Gurudwara Road near the pothole patch"),
    ],
}


def main() -> None:
    if "test" in (engine.url.database or ""):
        sys.exit("Refusing to add demo data to a test database.")
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    with SessionLocal() as db:
        cats = {r.ext: r for r in db.execute(text("""
            SELECT code AS ext, id, department_id, sla_hours
            FROM categories WHERE code IN ('C001', 'C003')""")).all()}
        if set(cats) != {"C001", "C003"}:
            sys.exit("Run `python -m app.catalog_sync` first: official categories C001 and C003 are missing.")
        user = db.scalar(text("SELECT id FROM users WHERE username = :u"), {"u": USER})
        if user is None:
            user = db.scalar(text("""INSERT INTO users (username, password_hash, role)
                                     VALUES (:u, '!demo-no-login', 'citizen') RETURNING id"""), {"u": USER})
        for locality, rows in SCENARIOS.items():
            exists = db.scalar(text("""SELECT count(*) FROM complaints WHERE citizen_id = :u AND locality = :l"""),
                               {"u": user, "l": locality})
            if exists:
                print(f"skip   {locality}: {exists} demo complaints already there")
                continue
            ids = []
            for code, ago, repaired_ago, title in rows:
                cat = cats[code]
                created = now - timedelta(days=ago)
                repaired = now - timedelta(days=repaired_ago) if repaired_ago is not None else None
                ids.append(db.scalar(text("""
                    INSERT INTO complaints (title, description, department_id, citizen_id, category_id, locality,
                                            taluka, pincode, urgency, status, created_at, sla_deadline, resolved_at,
                                            resolution_note, registration_number)
                    VALUES (:title, :description, :dept, :user, :cat, :loc, :taluka, :pin, 3, :status, :created,
                            :deadline, :repaired, :note, :reg)
                    RETURNING id"""), {
                    "title": f"[demo] {title}", "description": title, "dept": cat.department_id, "user": user, "cat": cat.id,
                    "loc": locality, "taluka": TALUKA, "pin": PIN, "created": created,
                    "status": "Resolved" if repaired else "Assigned",
                    "deadline": created + timedelta(hours=cat.sla_hours), "repaired": repaired,
                    "note": "Demo: repaired by the field team." if repaired else None,
                    "reg": _next_registration_number(db, created.year)}))
            print(f"added  {locality}: complaints {', '.join('#' + str(i) for i in ids)}")
        db.commit()
    print("Open Staff > Recurring hotspots (tick 'One incident reported many times' to compare).")


if __name__ == "__main__":
    main()
