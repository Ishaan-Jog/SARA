# Extended QA · 30 December 2026

[Detailed execution records](SARA_QA_Log.csv) · [Regression summary](REPORT.md) · [Acceptance plan](CASES.md) · [API status matrix](ROUTES.md)

The CSV groups related assertions into 64 test records. Some records summarize a suite and overlap individual cases. The 425-test baseline counts each backend, Node, Chrome and integration test once. Edge is a repeat of the 41 browser tests. See the individual records for the separate live and operational runs.

## Findings and disposition

| Test | Initial observation | Fix and retest |
|---|---|---|
| LD-04 | Ten simultaneous submits of one draft created ten rows and ten jobs. Nine responses conflicted. | Removed the inner commit from draft registration. The draft lock survives through key linkage. One 201 and nine 200s returned one ID. |
| LD-05 | Three equivalent drafts sharing a key collided with the unique complaint link. | Serialize by actor and submission key. Return the original complaint for identical draft JSON without mutating the other drafts. Different JSON returns 409. One creation and two replays passed. |
| DB-02 | The Docker probe required exactly six categories and failed at 36. | Require at least the six seeded categories. A synchronized catalog remained healthy. |
| DB-03 | Replaying 008–010 gave update and delete rights on protected tables. | Scoped grants to migration objects and repaired inherited baseline table grants in docker/security.sql. Verified seven tables on disposable storage and on both local Docker databases. Intake linkage still works. |
| AX | A div in the chat list and links around description-list entries were invalid. | Fixed chat and staff overview markup. Increased focus contrast and respected reduced motion. Chrome and Edge passed the automated checks. |
| MIC | Stopping tracks during unmount could trigger an upload. Late permissions and recorder setup failure could leave streams open. | Detached callbacks, stopped late or failed tracks and blocked repeat permission requests. Five browser scenarios passed per browser. |
| AI-12 | The QA harness used a removed trace read method. | Queried the private synthetic observation by its generated trace ID with observations.get_many. No trace content or keys are in this log. |

## Load observations

The runner uses synchronized threads against the ASGI application with real PostgreSQL connections and synthetic accounts. Timing covers TestClient request handling with database work. It excludes deployment network, ingress, remote models and production worker throughput. Each row is one wave. p95 uses nearest rank, so very small samples mostly show the slowest response.

| Operation | Concurrent requests | Median ms | p95 ms | Result |
|---|---:|---:|---:|---|
| Independent reports | 1 | 55 | 55 | 1 created |
| Independent reports | 10 | 291 | 312 | 10 created |
| Independent reports | 25 | 615 | 869 | 25 created |
| Same draft | 10 | 148 | 180 | 1 creation, 9 replays |
| Same key across drafts | 3 | 49 | 55 | 1 creation, 2 replays |
| Task creation and resolution | 2 | 46 | 50 | Resolution succeeded, late task conflicted |
| Repeated handoff | 5 | 87 | 104 | 1 transfer, 4 same-department refusals |
| Worker claims | 10 | 67 | 73 | 10 unique claims, one expired lease reclaimed separately |

The final disposable database held 38 complaints, 38 jobs and one transfer. No connections remained checked out. An additional offline test interrupted history indexing after 32 committed embeddings, resumed 302 and processed zero on the final repeat. The outage check used an unreachable test port followed by a new healthy process. No real service was stopped for the outage test.

## Reproduction

From the repository root, use Docker Desktop and a recent Docker Compose supporting !reset, the local .env.docker setup from README, Node 24 and an installed Chrome. Never use a production or shared deployment. The overlay replaces PostgreSQL storage with temporary memory. Stopping that database drops its QA state. Keep one unique project name for this run and use both files on every command. Run the load script only on a fresh empty fixture and run operations immediately afterward.

```powershell
$project = "sara-qa-" + [guid]::NewGuid().ToString("N")
$qa = @("compose", "--env-file", ".env.docker", "-p", $project, "-f", "compose.yaml", "-f", "compose.qa.yaml")
docker @qa build tests
docker @qa up -d --wait db
docker @qa exec -T db sh /bootstrap/migrate.sh
docker @qa run --rm -T tests python -m tests.qa_load
docker @qa run --rm -T tests python -m tests.qa_operations
```

Optional provider tests incur usage charges. They send only synthetic fixtures and the QA overlay disables public sharing. Use the trace-only flag for telemetry verification without model calls. The standalone microphone check briefly activates the default device locally, counts in-memory bytes and stops the track. The app tests use a generated tone with a simulated transcription endpoint. The live speech test uses machine-generated audio. Do not conflate these checks with human speech accuracy.

```powershell
docker @qa run --rm --no-deps -T api python -m tests.qa_live
docker @qa run --rm --no-deps -T api python -m tests.qa_live --trace-only
docker @qa down
node frontend/tests/microphone.mjs
npm.cmd --prefix frontend run test:browser
```

For Edge, set CHROME_PATH to the installed Edge executable and repeat the browser suite. The integrated workflow and normal regression commands are in REPORT.md. To repair already initialized local volumes run docker/security.sql as schema owner on each database, then verify grants. No data reset is needed.

## Limits

The 22 axe scans per browser cover all 19 routes with unavailable secondary data, two narrow localized pages and one filled preview. Keyboard coverage checks skip navigation, focus, and reduced-motion scrolling. This does not certify WCAG conformance. Manual screen-reader evaluation, visual review of every populated state, real-speaker transcription accuracy, iOS Safari and Firefox, prolonged multi-host load, storage exhaustion and actual infrastructure failover remain unverified. Live model tests are single synthetic observations, with practice categories for intake and a fixture executor for the assistant. They do not estimate model accuracy. Langfuse readback confirms ingestion with public sharing disabled in the QA process, without testing anonymous permissions or changing the normal deployment setting.
