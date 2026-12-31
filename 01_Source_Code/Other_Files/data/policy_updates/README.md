# Official policy updates (Extension 01)

`data/` holds the **V1 baseline** that SARA starts from (`catalog_sync` and `history_ingest` read it). Policy updates are **not** copied over it: they are applied while the app runs, in order (V2, then V3, then V4), from the admin **Live policy** page or `POST /policy/versions/{V}/activate`.

| Folder | Contents |
|---|---|
| `V4/` | Official HackFusion V4 update: `department_directory.csv` (28 departments), `grievance_category_master.csv` (60 categories, with `required_fields`, `evidence_mode`, `escalation_hours`), `local_rules.csv` (240 rules), `fields.csv` (8 questions) and `policy_cases.csv` (8,000 official test cases, `V4-xxxxx`, 6,660 NEW and 1,340 OPEN). |

Upload the first four files of a version together. `policy_cases.csv` is not uploaded: it is test data for checking routing after V4 is active. Add the official V2 and V3 folders here when available. Practice bundles for rehearsal: `python scripts/make_policy_samples.py policy_samples`.
