# Extension 01 · Live policy and schema changes

An administrator applies a new policy version (who handles each kind of complaint, how many days they have, and which extra questions citizens must answer) while SARA keeps running. Open cases keep their ID and history, deadlines are counted from the original submission, and citizens are asked only for what is missing. New complaints follow the new rules immediately. A broken update is explained row by row and the previous rules stay in force. Applying the same update twice changes nothing and sends no second work order.

## Update format

Four CSV files per version, validated together before anything is written ([app/policy_updates.py](app/policy_updates.py)):

| File | Holds |
|---|---|
| `department_directory.csv` | Departments (synthetic contacts only: `is_real_contact` must be False) |
| `grievance_category_master.csv` | Category → department, `sla_days`, protections, `required_fields` (`a|b`), optional `evidence_mode`, `escalation_hours` |
| `local_rules.csv` | Per category and taluka: department, `sla_days`, `require_review` |
| `fields.csv` | Questions: `field_id`, `prompt`, `type` (text, integer `a..b`, boolean, enum `x|y|z`) |

Errors carry file, row, item and a code: `DUPLICATE_ID`, `UNKNOWN_DEPARTMENT`, `UNKNOWN_FIELD`, `UNSAFE_CLOSURE` (a protected category may not allow automatic closure), `MISSING_COLUMNS`, `INVALID_SLA`, and others.

## What happens on activation

For every open case: the department and deadline are recomputed from the category and any local rule for its taluka (matched case-insensitively), with the deadline counted from `created_at`. Answers already given are kept, and missing or invalid ones are recorded. A `complaint_policy_history` row and an audit line are written, and a work order (`work_order.policy_updated`, unique per version and case) is queued only where the department or deadline changed. Protected categories stay in restricted review whatever a local rule says.

New complaints use `active_routing()` at creation: same department, deadline and questions, and a local `require_review` sends them to human review. Under V1 (no version activated) creation uses the catalog as before.

The version log is written in the same transaction as the change, so it always matches what was committed. A rejection is logged on its own.

## API

- `GET /policy/active` (anyone signed in), `GET /policy/versions` (admin: versions and log).
- `POST /policy/versions/{V}/validate` and `/activate` (admin; multipart `departments`, `categories`, `local_rules`, `fields`). Validate changes nothing. Activate returns `re_evaluated`, `work_orders_queued`, `missing_field_cases`, or 422 with `errors` and `active_version`.
- `GET /complaints/{id}/questions`: the unanswered questions with prompt, type, choices or range, and any error (owner and staff).
- `PATCH /complaints/{id}/answers` (the citizen who filed it): merges and validates answers. When nothing is missing, it also answers an open "missing information" follow-up (Extension 05).
- `GET /complaints/{id}/policy-history`. Complaint responses now include `policy_version`, `missing_fields` and `answers`.

## Screens

- **Live policy** (admin): the rules in force, a picker for the four files (matched by name), **Check without applying**, **Apply V… now**, the result, the error table, and the history.
- Citizen complaint page: **A few more details**, with one input per missing question (text, number with range, yes/no, or a choice).
- Case view: **Policy and extra questions**, showing the version, what is still missing, the answers, and each routing change ("Public Works Department → Road Inspection Department, deadline … → …").

## Official files

The official **V4** update is in [data/policy_updates/V4/](data/policy_updates/README.md) (28 departments, 60 categories, 240 local rules, 8 questions, plus 8,000 official test cases in `policy_cases.csv`, which is not uploaded). Upload its four CSV files on **Live policy**. `data/` itself stays the V1 baseline: never copy an update over it. Add the official V2 and V3 folders next to V4 when you have them.

After V4, new complaints follow V4's sensitivity flags too: a new C005 (water quality) complaint goes to restricted review, and V4's new categories (C031–C060) are routed normally instead of "unmapped" ([sql/014_active_policy_flags.sql](sql/014_active_policy_flags.sql)).

## Sample bundles

For rehearsal without the official V2 and V3 files: `python scripts/make_policy_samples.py policy_samples` writes samples built from `data/`, in the brief's story:

- **V2**: potholes in Nanded go to a new Road Inspection Department with 4 days, and every pothole report must name the nearest landmark.
- **V3**: leaks must say how many households are affected (1–500), and leaks in Kandhar need human review within 2 days.
- **V4**: pothole reports also ask the road type, and Nanded's pothole deadline becomes 3 days.
- **invalid_V3/**: duplicate_id, unknown_department, unknown_field and unsafe_closure.

Use the official files in the demo if you have them; the page accepts any bundle in this format.

## Demo check (about 3 minutes)

1. As a citizen, report a pothole in Nanded (taluka "Nanded"). It goes to Public Works with 5 days.
2. As an admin, open **Live policy**, choose the four V2 files, **Check without applying**, then **Apply V2 now**: "V2 is now in force. N open cases re-checked…".
3. Open the case: same ID; department Road Inspection; deadline 4 days after the original submission; "Still waiting for: Landmark"; the history line shows the change.
4. As the citizen, open the complaint: **A few more details** asks only "What is the nearest landmark?". Answer it.
5. Apply V2 again: "already in force… no work order was sent again". Apply `invalid_V3/unknown_field` as V3: rejected, with the row and reason, and V2 stays in force.
6. Report another pothole in Nanded: it goes straight to Road Inspection with 4 days and asks for the landmark.

Tests: [tests/test_extension01.py](tests/test_extension01.py).
