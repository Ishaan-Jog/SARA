"""Copy the official Category Master and Department Directory into the live catalog.

Run after `python -m app.ai.history_ingest` has loaded the demo_* tables:

    python -m app.catalog_sync

Idempotent: official departments are matched by external_department_id and
official categories by code (the official ID, e.g. "C003").

Practice categories (water_leakage, pothole, ...) are then folded into the
official catalog: each one maps to an official category and moves to that
category's official department, together with its complaints and officers.
Without this, "Water Supply" (practice) and "Water Supply Department" (official)
coexist and an officer in one never sees complaints routed to the other.
"""
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database import SessionLocal


def sync_catalog(db: Session) -> dict:
    official = db.scalar(text("SELECT count(*) FROM demo_categories"))
    if not official:
        raise ValueError("demo_categories is empty: run `python -m app.ai.history_ingest` first")

    # Departments: SLA default = the fastest official SLA among its categories.
    departments = db.execute(text(
        """
        INSERT INTO departments (name, sla_hours, external_department_id)
        SELECT d.department_name,
               COALESCE(MIN(c.sla_days) * 24, 72),
               d.department_id
        FROM demo_departments d
        LEFT JOIN demo_categories c ON c.responsible_department_id = d.department_id
        GROUP BY d.department_id, d.department_name
        ON CONFLICT (external_department_id) DO UPDATE SET
            name = EXCLUDED.name,
            sla_hours = EXCLUDED.sla_hours
        RETURNING id
        """
    )).fetchall()

    categories = db.execute(text(
        """
        INSERT INTO categories (code, name, department_id, sla_hours, external_category_id)
        SELECT c.category_id,
               LEFT(c.category || ' / ' || c.subcategory, 100),
               d.id,
               c.sla_days * 24,
               c.category_id
        FROM demo_categories c
        JOIN departments d ON d.external_department_id = c.responsible_department_id
        ON CONFLICT (code) DO UPDATE SET
            name = EXCLUDED.name,
            department_id = EXCLUDED.department_id,
            sla_hours = EXCLUDED.sla_hours,
            external_category_id = EXCLUDED.external_category_id
        RETURNING id
        """
    )).fetchall()

    # Illustrative SLA capacity for the new departments (009_sla_intelligence.sql).
    db.execute(text(
        """
        INSERT INTO sla_department_capacity (department_id, max_active_work_units)
        SELECT id, 10 FROM departments
        ON CONFLICT (department_id) DO NOTHING
        """
    ))

    moved = unify_practice_catalog(db)
    return {"departments": len(departments), "categories": len(categories), **moved}


# Practice code -> official category. water_leakage/pothole/drainage/streetlight
# match migration 008; low_water_pressure and garbage use the closest official subcategory.
PRACTICE_TO_OFFICIAL = {
    "water_leakage": "C003",        # Pipeline leakage
    "low_water_pressure": "C004",   # Irregular water supply
    "pothole": "C001",              # Potholes / damaged roads
    "drainage": "C008",             # Blocked drainage
    "garbage": "C006",              # Missed waste collection
    "streetlight": "C009",          # Streetlight not working
}


def unify_practice_catalog(db: Session) -> dict:
    """Move practice categories, their complaints and their officers onto the
    official departments. Safe to run repeatedly; returns what moved."""
    pairs = ", ".join(f"('{code}', '{ext}')" for code, ext in PRACTICE_TO_OFFICIAL.items())
    old_departments = db.execute(text(f"""
        WITH m(code, ext) AS (VALUES {pairs})
        SELECT DISTINCT p.department_id AS old_id, o.department_id AS new_id
        FROM m JOIN categories p ON p.code = m.code JOIN categories o ON o.code = m.ext
        WHERE p.department_id <> o.department_id
    """)).mappings().all()

    categories = db.execute(text(f"""
        WITH m(code, ext) AS (VALUES {pairs})
        UPDATE categories p SET department_id = o.department_id,
                                external_category_id = COALESCE(p.external_category_id, m.ext)
        FROM m JOIN categories o ON o.code = m.ext
        WHERE p.code = m.code AND (p.department_id <> o.department_id OR p.external_category_id IS NULL)
        RETURNING p.id
    """)).fetchall()

    # Only complaints still sitting in an old practice department move; a complaint that
    # a live policy (Extension 01) deliberately re-routed elsewhere is left alone.
    old_ids = [row["old_id"] for row in old_departments]
    complaints = db.execute(text(f"""
        WITH m(code, ext) AS (VALUES {pairs})
        UPDATE complaints c SET department_id = cat.department_id
        FROM categories cat JOIN m ON m.code = cat.code
        WHERE cat.id = c.category_id AND c.department_id = ANY(:old_ids)
          AND c.department_id <> cat.department_id
        RETURNING c.id
    """), {"old_ids": old_ids}).fetchall() if old_ids else []

    # Officers of a practice department that now has no categories follow it.
    officers = 0
    for row in old_departments:
        still_used = db.scalar(text("SELECT count(*) FROM categories WHERE department_id = :d"), {"d": row["old_id"]})
        if not still_used:
            officers += db.execute(text(
                "UPDATE users SET department_id = :new WHERE department_id = :old AND role = 'officer'"
            ), {"new": row["new_id"], "old": row["old_id"]}).rowcount
    return {"practice_categories_moved": len(categories), "complaints_moved": len(complaints), "officers_moved": officers}


def main():
    with SessionLocal() as db:
        result = sync_catalog(db)
        db.commit()
    print(f"Synced {result['departments']} departments and {result['categories']} categories; "
          f"moved {result['practice_categories_moved']} practice categories, {result['complaints_moved']} complaints "
          f"and {result['officers_moved']} officers onto the official departments")


if __name__ == "__main__":
    main()
