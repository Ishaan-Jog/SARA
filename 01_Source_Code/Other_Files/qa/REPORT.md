# SARA QA report · 30 December 2026

**Retest passed.** All four reported parsing defects and the task authorization finding have regression coverage. See the remaining manual trials below.

[Detailed test log](SARA_QA_Log.csv) · [Extended test procedures](EXTENDED.md) · [Acceptance checklist](CASES.md) · [HTTP execution matrix](ROUTES.md)

## Observed results

| Run | Passed | Failed | Evidence and boundary |
|---|---:|---:|---|
| Docker pytest | 356 | 0 | Includes 61 added cases. All 73 OpenAPI method/path pairs returned a 2xx at least once. 69 also produced at least one 4xx or 5xx. This measures requests, not statement or branch coverage. |
| Chrome against simulated responses | 41 | 0 | 19 page mounts with unavailable secondary data, 6 redirects, Marathi and Hindi at 360 px, login recovery, expiry, event filtering, delegated task completion 4 report scenarios, five simulated audio paths and a keyboard/reduced-motion test. Included 22 axe scans. Assertions check content and page exceptions, not visual fidelity. |
| Chrome through FastAPI TestClient and PostgreSQL | 1 | 0 | Synthetic registration and login, two English reports including skipped PIN, Hindi and Marathi with Devanagari PINs, database linkage, urgency, unchanged citizen role, IDs in success UI and both tracking pages. |
| Node logic | 27 | 0 | Location, urgency, dates, deadline and display helpers. See defects below. |
| Total | 425 | 0 | 425 tests in final runs, including overlapping checks at different layers. |
| TypeScript and Vite | Pass | | Production build completed. |

Local Windows checkout with pending chat and submission changes, Node 24.22.1, installed Chrome, Playwright Core, Docker Python 3.13 and PostgreSQL with pgvector on sara_test. No shared database, paid model calls or real outbound work orders were needed. The integrated test transports JSON through a subprocess, so it exercises actual React, FastAPI dependencies and SQL with a rolled-back fixture. It bypasses deployed HTTP, CORS, TLS and proxy behavior. CORS has separate API tests.

## Defect retest

The four original assertions in [logic.test.mjs](../frontend/tests/logic.test.mjs) pass. They exercise [parseAnswer.ts](../frontend/src/lib/parseAnswer.ts) directly.

| ID | Input | Previous result | Verified result |
|---|---|---|---|
| QA-01 | Urgency “not urgent” | 4, Serious | 2, Low |
| QA-02 | Taluka पुणे | Empty | पुणे preserved |
| QA-03 | PIN 411 033 | Empty | 411033 |
| QA-04 | Urgency 4.5 | 4 | No rating selected, citizen must clarify |

## Department task access

[Task permission tests](../tests/test_task_permissions.py) exercise authenticated API requests and check database state. The original array response is preserved. The staff interface requests permissions alongside tasks. Mutations independently verify current account, department, case status, active policy and task assignment under transaction locks.

| Actor | Read | Create | Status and transfer |
|---|---|---|---|
| Citizen or unrelated staff | Denied | Denied | Denied |
| Complaint department | Full task list | Open unrestricted case | Only tasks assigned to that department |
| Delegated department | Own tasks without sibling IDs, owner IDs or transfer history | Denied | Own tasks while assigned |
| Admin | All tasks | Open cases | All eligible tasks |

Officers need clearance to read protected work. Only admins change protected work or complete escalated tasks. No transfer after escalation or completion. The V4 test verifies loss of access to previously delegated work after a policy change. Browser simulation confirms completion without opening the parent complaint.

## Coverage guide

| Checklist | Primary automation and remaining checks |
|---|---|
| B01–03 | test_api, test_qa_contracts, test_backend_core, test_extension02. QA connection outage and staff CLI verified. |
| B04–07 | test_ai, test_chat_relevance, test_extraction, test_intake_catalog, test_routing_urgency, test_tools, test_frontend_ready, test_extension02. Regression mocks plus separate live smoke tests in EXTENDED.md. |
| B08–12 | test_case_memory, test_embeddings, test_vector_store, test_duplicate_scoring, test_sla_scoring, test_qa_contracts, test_backend_core. Offline index recovery passed. Large production-scale reindex untested. |
| B13–16 | test_policy, test_extension01, test_extension02, test_observability, test_backend_core, test_qa_operations. Worker tested via process_batch, admin HTTP process tested with empty queue. Live trace arrival and ten simultaneous worker claims verified. |
| B17–22 | test_extension03, test_task_permissions, test_evidence, test_drafts, test_extension05, test_hotspots, test_extension07, test_qa_operations and integration.test.mjs. Concurrent task conflict and microphone capture checked separately. |
| B23–25 | Fresh setup, migration replay, CLI samples, connection failure and bounded load checks passed. No sustained load or infrastructure failover. |
| F01–06 | browser.test.mjs, integration.test.mjs, logic.test.mjs. English, Hindi and Marathi submissions verified. Local microphone checked separately. Storage exhaustion and manual screen-reader trials remain open. |
| F07–12 | Chrome staff route smoke tests, role redirects, populated severity filter, delegated officer workflow and HTTP suite. Chrome and Edge plus automated contrast and keyboard checks passed for selected states. Detailed populated staff workflows remain partial. |

## Reproduction

Use the repository README setup for Docker and a migrated **local sara_test** volume. Run from the root, one command at a time. Use Node 24 and a local Chrome installation. Set CHROME_PATH to a Chromium executable if Chrome is outside its usual location. npm ci is needed only for initial dependency setup. Run the commands separately to retain each result.

```powershell
docker compose --env-file .env.docker run --build --rm tests python -m pytest -q --tb=short -p no:cacheprovider -p tests.qa_routes
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run test:browser
npm.cmd --prefix frontend run test:integration
```

The pytest plugin prints QA_ROUTES with template names and status codes only. Do not run the two Docker suites concurrently. The bridge refuses a different database target or a configured OpenAI key. Browser tests rebuild the production bundle and use isolated contexts. The browser run initially timed out on staff security at 4.5 seconds. A 30-second navigation ceiling and a separate 10-second element timeout allowed a clean rerun. The first admin dashboard test lost its worker writes at fixture savepoint teardown. The worker now runs outside that HTTP savepoint in the same test transaction. Neither adjustment establishes production performance.

**Additional runs** include a second 41-case pass on Edge, 12 live checks including private trace readback, a separate physical capture, and database load and operations scenarios. These are outside the 425 baseline count. See EXTENDED.md for test limits and remaining manual trials.
