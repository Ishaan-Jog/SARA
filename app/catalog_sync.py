"""Copy the official Category Master and Department Directory into the live catalog.

Run after `python -m app.ai.history_ingest` has loaded the demo_* tables:

    python -m app.catalog_sync

Idempotent: official departments are matched by external_department_id and
official categories by code (the official ID, e.g. "C003"). Existing practice
categories (water_leakage, pothole, ...) are left untouched.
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

    return {"departments": len(departments), "categories": len(categories)}


def main():
    with SessionLocal() as db:
        result = sync_catalog(db)
        db.commit()
    print(f"Synced {result['departments']} departments and {result['categories']} categories")


if __name__ == "__main__":
    main()
