"""Sample Extension 01 policy bundles (V2, V3, V4 and broken V3 variants).

These are SAMPLES built from the repo's data/ files, for tests and rehearsal when
the official HackFusion update files are not at hand. Use the official files in
the real demo if you have them: the Live policy page accepts any bundle in the
same four-file format.

    python scripts/make_policy_samples.py policy_samples

writes policy_samples/V2, V3, V4 and policy_samples/invalid_V3/<problem>/, each
with department_directory.csv, grievance_category_master.csv, local_rules.csv
and fields.csv.

* V2: potholes (C001) in Nanded go to a new Road Inspection Department with a
  4-day deadline, and every pothole report must name the nearest landmark.
* V3: pipeline leaks (C003) must say how many households are affected (1-500);
  leaks in Kandhar go to human review with a 2-day deadline.
* V4: pothole reports also ask the road type; Nanded's pothole deadline drops to 3 days.
* invalid_V3/duplicate_id, unknown_department, unknown_field, unsafe_closure:
  each must be rejected while the previous version stays active.
"""
from __future__ import annotations

import csv
import io
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
FILES = ("department_directory.csv", "grievance_category_master.csv", "local_rules.csv", "fields.csv")
RULE_COLS = ["category_id", "taluka", "department_id", "sla_days", "require_review"]
FIELD_COLS = ["field_id", "prompt", "type", "constraint"]

ROAD_INSPECTION = {
    "department_id": "D021", "department_name": "Road Inspection Department",
    "service_scope": "Road condition inspection and pothole repair supervision",
    "jurisdiction_type": "Taluka", "jurisdiction_mapping": "Nanded",
    "contact_email_demo": "demo-road-inspection@example.invalid", "contact_channel": "Mock email + mock webhook",
    "mock_webhook_id": "MOCK-WEBHOOK-D021", "is_real_contact": "False",
    "notes": "Synthetic demo routing entry added by sample policy V2; not an official contact.",
}


def _read(name: str) -> tuple[list[str], list[dict[str, str]]]:
    with open(DATA / name, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), [dict(r) for r in reader]


def _csv(cols: list[str], rows: list[dict[str, str]]) -> bytes:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=cols, lineterminator="\n")
    writer.writeheader()
    for r in rows:
        writer.writerow({c: r.get(c, "") for c in cols})
    return out.getvalue().encode("utf-8")


def _base() -> dict:
    dept_cols, depts = _read("department_directory.csv")
    cat_cols, cats = _read("grievance_category_master.csv")
    if "required_fields" not in cat_cols:
        cat_cols = cat_cols + ["required_fields"]
    for c in cats:
        c.setdefault("required_fields", "")
    return {"dept_cols": dept_cols, "depts": depts, "cat_cols": cat_cols, "cats": cats, "rules": [], "fields": []}


def _set_category(b: dict, cid: str, **values) -> None:
    for c in b["cats"]:
        if c["category_id"] == cid:
            c.update(values)


def _bundle(b: dict) -> dict[str, bytes]:
    return {
        "department_directory.csv": _csv(b["dept_cols"], b["depts"]),
        "grievance_category_master.csv": _csv(b["cat_cols"], b["cats"]),
        "local_rules.csv": _csv(RULE_COLS, b["rules"]),
        "fields.csv": _csv(FIELD_COLS, b["fields"]),
    }


def v2_state() -> dict:
    b = _base()
    b["depts"].append(dict(ROAD_INSPECTION))
    b["fields"].append({"field_id": "landmark", "prompt": "What is the nearest landmark?", "type": "text", "constraint": ""})
    _set_category(b, "C001", required_fields="landmark")
    b["rules"].append({"category_id": "C001", "taluka": "Nanded", "department_id": "D021", "sla_days": "4",
                       "require_review": "False"})
    return b


def v3_state() -> dict:
    b = v2_state()
    b["fields"].append({"field_id": "affected_households", "prompt": "About how many households are affected?",
                        "type": "integer", "constraint": "1..500"})
    _set_category(b, "C003", required_fields="affected_households")
    b["rules"].append({"category_id": "C003", "taluka": "Kandhar", "department_id": "D002", "sla_days": "2",
                       "require_review": "True"})
    return b


def v4_state() -> dict:
    b = v3_state()
    b["fields"].append({"field_id": "road_type", "prompt": "What kind of road is it?", "type": "enum",
                        "constraint": "Main road|Lane|Highway"})
    _set_category(b, "C001", required_fields="landmark|road_type")
    for r in b["rules"]:
        if r["category_id"] == "C001" and r["taluka"] == "Nanded":
            r["sla_days"] = "3"
    return b


def invalid_v3() -> dict[str, dict[str, bytes]]:
    cases = {}
    b = v3_state()
    b["depts"].append(dict(ROAD_INSPECTION))                      # D021 twice
    cases["duplicate_id"] = _bundle(b)
    b = v3_state()
    b["rules"].append({"category_id": "C008", "taluka": "Loha", "department_id": "D099", "sla_days": "3",
                       "require_review": "False"})
    cases["unknown_department"] = _bundle(b)
    b = v3_state()
    _set_category(b, "C003", required_fields="affected_households|water_meter_number")
    cases["unknown_field"] = _bundle(b)
    b = v3_state()
    _set_category(b, "C017", auto_resolution_allowed="True")     # a protected category
    cases["unsafe_closure"] = _bundle(b)
    return cases


def all_bundles() -> dict[str, dict[str, bytes]]:
    out = {"V2": _bundle(v2_state()), "V3": _bundle(v3_state()), "V4": _bundle(v4_state())}
    for name, files in invalid_v3().items():
        out[f"invalid_V3/{name}"] = files
    return out


def main(target: str) -> None:
    root = Path(target)
    for name, files in all_bundles().items():
        folder = root / name
        folder.mkdir(parents=True, exist_ok=True)
        for filename, data in files.items():
            (folder / filename).write_bytes(data)
        print(f"wrote {folder}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "policy_samples")
