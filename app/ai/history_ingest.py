import csv
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar
from pydantic import BaseModel, ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.database import SessionLocal
from app.ai.history_schemas import (
    DepartmentRecord,
    CategoryRecord,
    GrievanceRecord
)


T = TypeVar("T", bound=BaseModel)


@dataclass
class HistoryDataset:
    departments: list[DepartmentRecord]
    categories: list[CategoryRecord]
    grievances: list[GrievanceRecord]


def read_csv(
    path: Path,
    schema: type[T]
) -> list[T]:
    records = []

    with path.open(
        mode="r",
        encoding="utf-8-sig",
        newline=""
    ) as file:
        reader = csv.DictReader(file)
        expected = set(schema.model_fields)
        actual = set(reader.fieldnames or [])

        if expected != actual:
            raise ValueError(
                f"{path.name}: unexpected CSV headers"
            )

        for line_number, row in enumerate(
            reader,
            start=2
        ):
            try:
                records.append(
                    schema.model_validate(row)
                )
            except ValidationError as exc:
                raise ValueError(
                    f"{path.name}: invalid row "
                    f"{line_number}"
                ) from exc

    if not records:
        raise ValueError(
            f"{path.name} contains no records"
        )

    return records


def ensure_unique(
    records: list[T],
    id_field: str
) -> None:
    ids = [
        getattr(record, id_field)
        for record in records
    ]

    if len(ids) != len(set(ids)):

        raise ValueError(
            f"Duplicate {id_field} values"
        )


def load_dataset(
    directory: Path
) -> HistoryDataset:

    departments = read_csv(
        directory / "department_directory.csv",
        DepartmentRecord
    )

    categories = read_csv(
        directory / "grievance_category_master.csv",
        CategoryRecord
    )

    grievances = read_csv(
        directory / "mock_grievance_history.csv",
        GrievanceRecord
    )

    ensure_unique(
        departments,
        "department_id"
    )

    ensure_unique(
        categories,
        "category_id"
    )

    ensure_unique(
        grievances,
        "grievance_id"
    )

    department_map = {
        d.department_id: d
        for d in departments
    }

    category_map = {
        c.category_id: c
        for c in categories
    }

    for category in categories:

        if (
            category.responsible_department_id
            not in department_map
        ):
            raise ValueError(
                f"{category.category_id}: "
                "unknown department"
            )

    for grievance in grievances:

        category = category_map.get(
            grievance.category_id
        )

        if category is None:

            raise ValueError(
                f"{grievance.grievance_id}: "
                "unknown category"
            )

        if grievance.department_id not in department_map:

            raise ValueError(
                f"{grievance.grievance_id}: "
                "unknown department"
            )

        comparisons = [
            (
                grievance.category,
                category.category
            ),
            (
                grievance.subcategory,
                category.subcategory
            ),
            (
                grievance.department_id,
                category.responsible_department_id
            ),
            (
                grievance.sla_days,
                category.sla_days
            ),
            (
                grievance.sensitive,
                category.sensitive
            ),
            (
                grievance.identity_hiding,
                category.identity_hiding
            )
        ]

        if any(a != b for a, b in comparisons):

            raise ValueError(
                f"{grievance.grievance_id}: "
                "inconsistent category metadata"
            )

    return HistoryDataset(
        departments=departments,
        categories=categories,
        grievances=grievances
    )


ALLOWED_TABLES = {
    "demo_departments": DepartmentRecord,
    "demo_categories": CategoryRecord,
    "demo_grievances": GrievanceRecord
}


def insert_records(
    db: Session,
    table: str,
    records: list[T]
) -> None:

    schema = ALLOWED_TABLES.get(table)

    if schema is None:

        raise ValueError("Unsupported table")

    if not records:
        return

    if any(
        type(record) is not schema
        for record in records
    ):
        raise ValueError(
            "Records do not match destination table"
        )

    columns = list(schema.model_fields)

    column_names = ", ".join(columns)

    placeholders = ", ".join(
        f":{column}" for column in columns
    )

    statement = text(
        f"INSERT INTO {table} "
        f"({column_names}) "
        f"VALUES ({placeholders})"
    )

    payloads = [
        record.model_dump()
        for record in records
    ]

    db.execute(
        statement,
        payloads
    )


def insert_snapshot(
    db: Session,
    dataset: HistoryDataset
) -> None:

    for table in ALLOWED_TABLES:

        exists = db.scalar(
            text(
                f"SELECT EXISTS "
                f"(SELECT 1 FROM {table})"
            )
        )

        if exists:

            raise ValueError(
                f"{table} already contains data. "
                "This importer expects empty demo tables."
            )

    insert_records(
        db,
        "demo_departments",
        dataset.departments
    )

    insert_records(
        db,
        "demo_categories",
        dataset.categories
    )

    insert_records(
        db,
        "demo_grievances",
        dataset.grievances
    )


def main():

    dataset = load_dataset(
        Path("data")
    )

    with SessionLocal() as db:

        with db.begin():

            insert_snapshot(
                db,
                dataset
            )

    print(
        f"Imported {len(dataset.departments)} departments"
    )

    print(
        f"Imported {len(dataset.categories)} categories"
    )

    print(
        f"Imported {len(dataset.grievances)} grievances"
    )


if __name__ == "__main__":
    main()