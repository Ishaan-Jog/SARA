# SARA frontend brief (for whoever builds the UI, human or AI agent)

The app built from this brief is in [frontend/](frontend/README.md). This is the trimmed, buildable version of the long "master frontend prompt". Everything below is checked against the backend on `main`. **The backend is the source of truth: do not change backend code, invent endpoints or fake data.** If something you want is not listed here, it does not exist yet. Ask the backend owner rather than mocking it.

Read [AGENTS.md](AGENTS.md) and [CONTEXT.md](CONTEXT.md) first. The full contract is always at `http://127.0.0.1:8000/docs` (Swagger) and `/openapi.json`.

## 1. Stack and setup

- `frontend/` folder in this repo: **React + TypeScript + Vite + Tailwind CSS + React Router + Lucide icons + Recharts** (charts only where listed).
- Backend URL comes from `VITE_API_URL` (default `http://127.0.0.1:8000`). Never put any secret in `VITE_*` variables: everything in them ships to the browser.
- CORS: the API allows `http://localhost:5173` and `http://127.0.0.1:5173` (Vite's default). For another port, set `FRONTEND_ORIGINS=http://localhost:3000,...` in the backend env.
- Auth: `POST /auth/login` → `{access_token}`; send `Authorization: Bearer <token>` on every call. Tokens last 30 minutes; on any `401`, clear the token and go to sign-in. Keep the token in memory or `sessionStorage`.
- Role comes from `GET /auth/me` → `{id, username, role: "citizen"|"officer"|"admin", department_id}`. Use it only to choose which screens to show. **The backend enforces every permission**; a hidden button is not security.
- Errors: FastAPI returns `{detail: string}` (or a list of validation errors for 422). Show `detail` to the user in plain words.

Design: colours, type and tone from the master prompt (navy `#172B4D`, primary `#315E91`, teal `#168B82`, saffron accent `#E9A34A` used sparingly, Inter). Large readable text for citizens, mobile-first.

## 2. Endpoints and who may call them

| Method + path | Who | Request → response |
|---|---|---|
| `POST /auth/register` | anyone | `{username, password}` → user (always a citizen). Username 3-100 chars of `a-z 0-9 _ . -`; password 12-128 chars |
| `POST /auth/login` | anyone | `{username, password}` → `{access_token, token_type}` |
| `GET /auth/me` | signed in | → `{id, username, role, department_id}` |
| `GET /categories`, `GET /departments` | signed in | → `[{id, code, name, department_id, sla_hours}]`, `[{id, name, sla_hours}]` |
| `POST /intake/speak` | citizen | `{text ≤600, language: en\|hi\|mr}` → MP3 of one of SARA's messages. Fallback only when the browser has no voice for the language; 503 without a key |
| `POST /intake/transcribe` | citizen | multipart field `audio` plus optional `language` (`en`/`hi`/`mr`, the interface language as a hint) (webm/mp4/m4a/mp3/wav, ≤10 MB) → `{text, languages}`. 422 = unusable audio, 503 = voice unavailable (fall back to typing) |
| `POST /intake/extract` | citizen | `{text}` (≤3000 chars) → `ComplaintPreview` + `report_id` (UUID) + `requires_review`. Saves a protected draft only; no complaint yet |
| `POST /intake/confirm` | citizen (owner of the report) | `{report_id, confirmed: true, payload: ComplaintCreate}` → `Complaint` (201). Same report again returns the same complaint; expires after 24 h (409) |
| `POST /complaints` | citizen | `ComplaintCreate` → `Complaint` (201). Manual path only: the chat flow uses `/intake/confirm` |
| `GET /complaints?status=&skip=&limit=` | signed in | citizens: own; officers: own department; admins: all |
| `GET /complaints/{id}` | signed in, scoped | → `Complaint`; 404 when not allowed (restricted cases hide as 404) |
| `POST /complaints/{id}/confirm-resolution` | citizen owner | only when status is `Resolved` → status `Closed` |
| `POST /complaints/{id}/reopen` | citizen owner | only when `Resolved` → `Reopened` (no body; see gaps) |
| `PATCH /complaints/{id}/status` | officer/admin | `{status, resolution_note?}`. Allowed: Pending→Assigned, Assigned→In Progress, Reopened→In Progress, In Progress→Resolved |
| `GET /complaints/{id}/audit-logs` | officer/admin | → `[{id, action, actor, created_at}]` |
| `GET /complaints/{id}/analysis` | officer/admin | the officer's case view (below) |
| `GET /review-queue?queue=HUMAN_REVIEW\|RESTRICTED_REVIEW` | officer/admin (restricted: admin or cleared officer, else 403) | → `[{id, title, status, urgency, created_at, sla_deadline, queue, reason_code, rule_text, mask_identity}]`; masked titles arrive as `[Identity-protected case]` |
| `GET /sla/risks`, `GET /sla/risks/{id}`, `POST /sla/scan`, `GET /sla/alerts?active_only=` | admin | risk objects (below) |
| `GET /duplicates/proposals`, `POST /duplicates/{id}/propose`, `POST /duplicates/proposals/{pid}/decision`, `GET /duplicates/incidents/{iid}` | admin | proposals `{id, incoming_id, anchor_id, semantic_similarity, hours_apart, duplicate_score, status}`; decision body `{decision: "approve"\|"reject", note}` |
| `GET /agent-runs?status=`, `POST /agent-runs/process` | admin | runs (below); process returns 503 if AI keys are missing |
| `GET /outbox/notifications`, `GET /outbox/webhooks` | admin | outbox rows (below) |
| `POST /complaints/escalate-overdue` | admin | marks overdue complaints escalated |
| `POST /complaints/{id}/evidence`, `GET /complaints/{id}/evidence`, `GET /evidence/{id}/image`, `POST /complaints/{id}/evidence/assess`, `GET /evidence-reviews`, `POST /evidence-reviews/{id}/decision` | staff (citizen: own complaint, before photo only; reviews: admin) | field verification, see [EXTENSION_04.md](EXTENSION_04.md) |
| `GET /security/events?severity=&limit=&offset=`, `GET /security/review` | admin | prompt-injection and abuse signals (codes only, no user text); see [EXTENSION_02.md](EXTENSION_02.md) |
| `POST /assistant/chat` | citizen | `{message}` → `{answer, tool_results}`: status questions about the citizen's own complaints |

### Shapes you will render

- **ComplaintPreview** (from `/intake/extract`, plus `report_id` and `requires_review`): `{draft: {language, title, description, category_code, location: {locality, taluka, pincode}, urgency}, missing_fields: string[], validation_errors: string[], ready_for_confirmation: boolean, payload: ComplaintCreate | null}`. Any draft field may be `null`.
- **ComplaintCreate**: `{title, description, category_code, location: {locality, taluka, pincode?}, urgency 1-5}` (pincode = 6 digits starting 1-9).
- **Complaint**: `{id, title, description, location, urgency, category_code, department, status, created_at, sla_deadline, resolved_at, escalated_at, resolution_note}`. Status is one of `Pending, Assigned, In Progress, Resolved, Reopened, Closed`.
- **Analysis**: `{complaint_id, policy: {queue, reason_code, rule_text, mask_identity, external_ai_allowed, ai_may_propose_resolution, external_category_id, policy_version, decided_at} | null, agent_runs: [{run_id, status, attempts, last_error_code, result, updated_at}], recommendations: [{status, steps: [{action, source_id, evidence_quote}], source_ids, model, created_at}], duplicate_proposals: [...], sla_alerts: [{risk_score, risk_level, alert_details, active, last_evaluated_at}], ai_audit: [{actor, agent, action, model, confidence, reason_code, reasoning, details, created_at}], labels}`. Show `labels` as the AI disclaimer.
- **Agent run `result`** (when finished) includes `trace: {trace_id, public?, url?}`. **Langfuse link = `result.trace.url`.** If there is no `url`, show "Trace unavailable"; never build or guess a link.
- **SLA risk**: `{complaint_id, department_id, external_category_id, status, urgency, created_at, sla_deadline, active_reports, active_work_units, capacity, risk: {score, level: "normal"|"watch"|"high", factors: {T, D, H, B}, contributions, elapsed_hours, remaining_hours, deadline_reached, overdue, warnings, alert_reasons, recommendation, requires_review}}`. R = 0.4T + 0.3D + 0.2H + 0.1B: T = elapsed share of the SLA, D = department history, H = category history, B = current backlog. Label it a **prediction**; `overdue` is the only actual breach.
- **Outbox**: notifications `{id, complaint_id, channel, audience, template, payload, status: pending|simulated|failed, created_at}`; webhooks `{id, complaint_id, mock_webhook_id, event, payload, status: pending|delivered|simulated|failed, attempts, last_error, created_at}`. Show "Simulated" for `simulated`; never say "delivered" unless status is `delivered`.

## 3. Build now (in this order)

**Citizen portal**
1. **Sign in / register** (username + password).
2. **Home**: hero ("Your Voice Deserves to Be Heard."), the 4 "how it works" steps, trust points. No invented statistics, no government logos.
3. **Complaint chat** (the core): the citizen types, or records voice → `/intake/transcribe` → the text is shown in the input box to edit before sending. Keep the conversation; on each turn send **all citizen messages joined** to `/intake/extract`. Show what SARA understood, and ask for each item in `missing_fields` with friendly questions (urgency as 1-5 buttons). Suggested prompts from the master prompt. Never show a transcript that the API did not return.
4. **Preview card** → **Edit details** (editable form, category picker from `/categories`) → **"Please review your complaint before submission."** → **Confirm & Submit**. The frontend now sends the autosaved draft with the preview's `report_id` through `POST /drafts/{id}/submit` and an `Idempotency-Key` (Extension 05, same Extension 02 checks); `POST /intake/confirm` with `report_id`, `confirmed: true` and `payload` remains available. If `requires_review` is true, tell the citizen an officer will review it first. Nothing is submitted without that click.
5. **Success screen**: real `id` from the response, submission date, category, status, a copy-ID button, "Track complaint".
6. **My complaints**: cards from `GET /complaints`, with filters (All / Assigned / In Progress / Resolved / Reopened / Closed), search by ID or title, and newest-first sorting. Include an empty state.
7. **Complaint detail + timeline**: build the timeline only from real fields (`created_at`, `status`, `resolved_at`, `escalated_at`, `resolution_note`). Do not show stages the complaint hasn't reached.
8. **Resolution check** when status is `Resolved`: "Has your problem actually been resolved?" → **Yes** = `confirm-resolution`, **No** = confirm dialog → `reopen`, then reload and show the new status from the response.
9. **Language switch EN / हिंदी / मराठी** for all interface labels (one dictionary file). The AI already understands all three, so the chat text needs no translation.

**Officer command centre** (sidebar layout; show items by role: officer = queue + case view; admin = everything)
1. **Overview**: counts computed from `GET /complaints` (by status) plus the review-queue length and active SLA alerts. Charts are optional: status and category bars from the same list.
2. **Grievance list**: table from `GET /complaints` (ID, title, category, department, urgency, status, SLA deadline) → row opens the case view.
3. **Case analysis** (`/complaints/{id}` + `/analysis` + `/audit-logs`): the citizen's text clearly labelled as the original. Then the policy panel (queue, reason_code, rule_text, mask_identity, external AI allowed, AI may propose resolution); case memory (each step with its `source_id` GRV case and evidence quote, labelled "supporting evidence, not a decision"); duplicate proposals; the SLA alert with factors; AI audit events (AI_SYSTEM) separated from human audit lines; agent runs with an **Open trace** link. Status buttons show only the transitions allowed above.
4. **Human review**: two tabs, HUMAN_REVIEW and RESTRICTED_REVIEW (the second shows a "clearance required" state when the API returns 403).
5. **SLA intelligence** (admin): ranked `/sla/risks` with level badges (normal / watch / high), a T/D/H/B bar per case, `alert_reasons` and `recommendation`, a **Run scan** button, and the alerts list.
6. **Duplicates** (admin): pending proposals with scores and hours apart, **Approve / Reject** with a required note, and the incident view listing every member complaint with its own ID. There is no delete or merge.
7. **Agent runs + observability** (admin): run table (run_id, complaint, status, attempts, error, updated); **Process now** button; detail shows `result` (queue, actions, analyses) and **Open trace / Copy trace link** from `result.trace.url`. Add a static pipeline diagram (policy gate → embedding → case memory → duplicates / SLA / recurrence → decision → actions) labelled "how a run works". It is not live activity.
8. **Outbox** (admin): notifications and mock webhooks, with a "Simulated" badge.

## 4. Do not build (not supported by the backend)

- Public tracking by ID without signing in (citizens only see their own complaints, by design).
- "Assign to department", "Request more information", department management, settings: no endpoints.
- A per-complaint AI summary, a confidence score, or subcategories: not stored. Show the citizen's own text and the policy fields instead.
- Separate email and WhatsApp channels: there is one notification outbox.
- A fake demo mode, hard-coded statistics, invented risk percentages, or any fixture data in the app.
- Sending anything to the dataset's placeholder emails or webhook IDs.

## 5. Gaps to know about (backend, not the frontend's job)

- Without an OpenAI key, `/intake/extract` still works with a conservative offline draft (fewer fields filled); the citizen fills the rest in the edit form.
- `reopen` takes no reason. Do not pretend a dispute reason was saved. Ask the backend owner if you need it.
- Audit logs, the analysis view and the review queue are staff-only; the citizen timeline uses complaint fields.
- `/agent-runs/process` needs an OpenAI key on the server; Langfuse links need the LANGFUSE_* settings (README §6).
- No pagination metadata: use `skip`/`limit` with a "load more" button.

## 6. Demo scenarios to rehearse

1. **Routine**: citizen speaks or types a water-leak complaint → preview → confirm → admin presses Process now → case view shows ROUTINE, a recommendation citing a GRV case, the work order in the outbox, and the Langfuse trace.
2. **Sensitive**: a harassment complaint (category C017) → RESTRICTED_REVIEW; an uncleared officer gets 404 or 403; admin sees the masked title; the trace has no embedding or model steps.
3. **Duplicates / SLA**: three similar leak reports near one bus stand → proposals → approve → incident with three separate complaint IDs; Run scan → SLA alerts with factors and escalation webhooks in the outbox.

## 7. Done means

Every listed screen calls the real API; loading, empty and error states exist; it works at 360 px width; keyboard focus is visible; no secrets are in the bundle; and all three scenarios run end to end against the Docker backend.
