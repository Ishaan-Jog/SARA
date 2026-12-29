# SARA frontend

React 19 + TypeScript + Vite + Tailwind CSS 4, with React Router, Lucide icons and Recharts (staff charts only). The spec is [FRONTEND_BRIEF.md](../FRONTEND_BRIEF.md). The FastAPI backend is the source of truth: this app calls only its real endpoints and enforces nothing on its own.

## Run it

The API must be running first (`docker compose --env-file .env.docker up -d --wait` from the repo root).

**With Node 20 or newer installed:**

~~~powershell
cd frontend
npm install
npm run dev
~~~

**Without Node, using Docker:**

~~~powershell
docker compose --env-file .env.docker --profile web up -d web
~~~

Open http://localhost:5173. The API accepts browser calls from this address by default (`FRONTEND_ORIGINS` on the backend). To point at another API, copy `.env.example` to `.env` and set `VITE_API_URL`. Never put secrets in `VITE_*` variables: they ship to the browser.

`npm run build` typechecks and writes a static site to `dist/`.

## Accounts

- **Citizen:** create one on the Sign in page.
- **Officer or admin:** `docker compose --env-file .env.docker exec api python -m app.create_staff NAME admin` (or `officer --department "Water Supply"`). Staff accounts cannot be registered from the browser.

Citizens land on Report a problem; staff land on the officer workspace at `/staff`. Officers see their department's grievances and the review queue. Admins also see SLA intelligence, duplicate incidents, agent runs, notifications and security events.

## What talks to what

| Screen | API |
|---|---|
| Sign in / create account | `POST /auth/login`, `POST /auth/register`, `GET /auth/me` |
| Report a problem (chat) | `POST /intake/extract` per message, `POST /intake/transcribe` for voice (with the interface language as a hint), `POST /intake/speak` for Listen when the device has no voice, `POST/PATCH /drafts` (autosave), `POST /drafts/{id}/submit` with an `Idempotency-Key` on Confirm and submit (kept on the device and retried while offline), `GET /categories`, `GET /departments` |
| My complaints, detail | `GET /complaints`, `GET /complaints/{id}`, `POST /complaints/{id}/confirm-resolution`, `POST /complaints/{id}/reopen` |
| Overview, Grievances | `GET /complaints` (paged), `GET /review-queue`, `GET /sla/alerts`, `GET /agent-runs` |
| Case analysis | `GET /complaints/{id}`, `GET /complaints/{id}/analysis`, `GET /complaints/{id}/audit-logs`, `PATCH /complaints/{id}/status` |
| Human review | `GET /review-queue?queue=HUMAN_REVIEW\|RESTRICTED_REVIEW` (403 shows the clearance message) |
| SLA intelligence | `GET /sla/risks`, `GET /sla/alerts`, `POST /sla/scan`, `POST /complaints/escalate-overdue` |
| Duplicate incidents | `GET /duplicates/proposals`, `POST /duplicates/{id}/propose`, `POST /duplicates/proposals/{id}/decision`, `GET /duplicates/incidents/{id}` |
| Agent runs | `GET /agent-runs`, `POST /agent-runs/process`; Langfuse links come from `result.trace.url` |
| Notifications & actions | `GET /outbox/notifications`, `GET /outbox/webhooks` |
| Repair evidence (case view), Evidence review | `POST/GET /complaints/{id}/evidence`, `GET /evidence/{id}/image` (fetched with the token), `POST /complaints/{id}/evidence/assess`, `GET /evidence-reviews`, `POST /evidence-reviews/{id}/decision` |
| My complaints: unfinished reports, replies; complaint page: extra questions | `GET /drafts`, `POST /drafts/{id}/discard`, `GET /followups/mine`, `POST /followups/{id}/answered`, `GET /complaints/{id}/questions`, `PATCH /complaints/{id}/answers` |
| Silent citizens (officers and admins), case view "Waiting for the citizen" | `GET/POST /followups`, `POST /followups/scan` (admin, simulated clock) |
| Live policy (admin), case view "Policy and extra questions" | `GET /policy/active`, `GET /policy/versions`, `POST /policy/versions/{V}/validate`, `POST /policy/versions/{V}/activate`, `GET /complaints/{id}/policy-history` |
| Recurring hotspots (officers and admins), case-view note | `GET /hotspots`, `GET /complaints/{id}/hotspot`, `POST /hotspots/scan` (admin), `GET /hotspots/inspections`, `POST /hotspots/inspections/{id}/decision` |
| Security events | `GET /security/events` |

## How the chat works

Each citizen message is sent, together with the earlier ones, to `/intake/extract`. The "What SARA understood" panel shows the draft the API returns. SARA then asks only for what is still missing: category and urgency as buttons, place, taluka and PIN code as typed answers. Those answers are used exactly as typed, and the PIN code can be skipped. The conversation is autosaved as a draft (resume it from My complaints). Nothing is submitted until the citizen presses **Confirm and submit**, which sends the draft (carrying the preview's `report_id`) with a fixed `Idempotency-Key`; without a connection it waits on the device and is retried on reconnect, always giving one complaint ([EXTENSION_05.md](../EXTENSION_05.md)). Voice recordings are turned into text by the API and placed in the input box for the citizen to check; they are never sent on their own. The chosen interface language goes along as a hint (Hindi and Marathi also hint English, since speakers often mix). Every SARA message has a **Listen** button: it uses the device's own voice for that language when there is one (free, offline), otherwise the API's `/intake/speak`, and says plainly when neither is available.

Without an OpenAI key the API still returns a conservative offline draft, so the whole flow works; the citizen fills more fields by hand.

## Languages

Interface text is in English, हिंदी and मराठी (`src/lib/i18n.tsx`), chosen from the header and remembered in the browser. The staff workspace is in English. Mukta is bundled for Latin and Devanagari, so no font is loaded from the internet.

## Accessibility

Mobile-first down to 360 px, keyboard focus visible (saffron ring), skip links, labelled controls and live regions in the chat, reduced-motion respected, and text colours that pass 4.5:1 on white.
