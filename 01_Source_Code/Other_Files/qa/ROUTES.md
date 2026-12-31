# HTTP execution matrix · 2026-12-30

The optional tests.qa_routes plugin observed these status codes in the 356-test Docker run. Each row identifies one method and OpenAPI path template. See [cases](CASES.md) for the intended checks. A 2xx records a successful request. The data does not measure decision branches or prove that every response field was asserted. The anonymous contract checks submit no body. Mocked dependencies include AI, audio and delivery.

| Operation | Case family | Observed HTTP statuses |
|---|---|---|
| `GET /` | B01 | 200 |
| `GET /agent-runs` | B15 | 200, 401, 422 |
| `GET /auth/me` | B02 | 200, 401 |
| `GET /categories` | B01 | 200 |
| `GET /complaints` | B03 | 200, 401 |
| `GET /complaints/{complaint_id}` | B03 | 200, 401, 404 |
| `GET /complaints/{complaint_id}/analysis` | B15 | 200, 401, 403 |
| `GET /complaints/{complaint_id}/audit-logs` | B03 | 200, 401 |
| `GET /complaints/{complaint_id}/evidence` | B18 | 200, 401, 404 |
| `GET /complaints/{complaint_id}/hotspot` | B21 | 200, 401, 403 |
| `GET /complaints/{complaint_id}/policy-history` | B13 | 200, 401 |
| `GET /complaints/{complaint_id}/questions` | B13 | 200, 401, 404 |
| `GET /complaints/{complaint_id}/tasks` | B17 | 200, 401, 403, 404 |
| `GET /departments` | B01 | 200 |
| `GET /drafts` | B19 | 200, 401 |
| `GET /drafts/{draft_id}` | B19 | 200, 401, 404 |
| `GET /duplicates/incidents/{incident_id}` | B11 | 200, 401, 403 |
| `GET /duplicates/proposals` | B11 | 200, 401 |
| `GET /escalations/{complaint_id}/timeline` | B22 | 200, 401, 403, 404 |
| `GET /evidence-reviews` | B18 | 200, 401 |
| `GET /evidence/{evidence_id}/image` | B18 | 200, 401 |
| `GET /followups` | B20 | 200, 401 |
| `GET /followups/mine` | B20 | 200, 401 |
| `GET /health` | B01 | 200 |
| `GET /hotspots` | B21 | 200, 401, 403 |
| `GET /hotspots/inspections` | B21 | 200, 401 |
| `GET /outbox/notifications` | B16 | 200, 401, 422 |
| `GET /outbox/webhooks` | B16 | 200, 401, 422 |
| `GET /policy/active` | B13 | 200, 401 |
| `GET /policy/schema/{category_code}` | B13 | 200, 401 |
| `GET /policy/versions` | B13 | 200, 401 |
| `GET /review-queue` | B13–15 | 200, 401, 403, 422 |
| `GET /security/events` | B14 | 200, 401, 403 |
| `GET /security/review` | B14 | 200, 401 |
| `GET /sla/alerts` | B12 | 200, 401, 403 |
| `GET /sla/risks` | B12 | 200, 401, 422 |
| `GET /sla/risks/{complaint_id}` | B12 | 200, 401 |
| `GET /tasks/delegated` | B17 | 200, 401 |
| `PATCH /complaints/{complaint_id}/answers` | B13 | 200, 401 |
| `PATCH /complaints/{complaint_id}/status` | B03 | 200, 401, 403, 404, 409 |
| `PATCH /drafts/{draft_id}` | B19 | 200, 401, 404 |
| `PATCH /tasks/{task_id}/status` | B17 | 200, 400, 401, 403, 404 |
| `POST /agent-runs/process` | B15 | 200, 401, 403 |
| `POST /assistant/chat` | B06 | 200, 401 |
| `POST /auth/login` | B02 | 200, 401, 422 |
| `POST /auth/register` | B02 | 201, 422 |
| `POST /complaints` | B03 | 201, 401, 422 |
| `POST /complaints/escalate-overdue` | B22 | 200, 401, 403 |
| `POST /complaints/{complaint_id}/confirm-resolution` | B22 | 200, 401, 403, 409 |
| `POST /complaints/{complaint_id}/evidence` | B18 | 201, 401, 403 |
| `POST /complaints/{complaint_id}/evidence/assess` | B18 | 201, 401 |
| `POST /complaints/{complaint_id}/reopen` | B22 | 200, 401, 404, 409 |
| `POST /complaints/{complaint_id}/tasks` | B17 | 201, 401, 403, 404, 409, 422 |
| `POST /drafts` | B19 | 201, 401, 409 |
| `POST /drafts/{draft_id}/discard` | B19 | 200, 401, 404 |
| `POST /drafts/{draft_id}/submit` | B19 | 200, 201, 401, 409, 422 |
| `POST /duplicates/proposals/{proposal_id}/decision` | B11 | 200, 401, 403, 409 |
| `POST /duplicates/{complaint_id}/propose` | B11 | 200, 401, 403, 409 |
| `POST /escalations/sweep` | B22 | 200, 401, 403 |
| `POST /evidence-reviews/{review_id}/decision` | B18 | 200, 401, 403, 409 |
| `POST /followups` | B20 | 201, 401, 404 |
| `POST /followups/scan` | B20 | 200, 401 |
| `POST /followups/{complaint_id}/answered` | B20 | 200, 401, 404 |
| `POST /hotspots/inspections/{inspection_id}/decision` | B21 | 200, 401, 403, 409 |
| `POST /hotspots/scan` | B21 | 200, 401, 403 |
| `POST /intake/confirm` | B04–07 | 201, 401, 404, 409, 422 |
| `POST /intake/extract` | B04–07 | 200, 401, 422 |
| `POST /intake/speak` | B04–07 | 200, 401, 403, 422, 503 |
| `POST /intake/transcribe` | B04–07 | 200, 401, 403, 422, 503 |
| `POST /policy/versions/{version}/activate` | B13 | 200, 401, 403, 422 |
| `POST /policy/versions/{version}/validate` | B13 | 200, 401 |
| `POST /sla/scan` | B12 | 200, 401 |
| `POST /tasks/{task_id}/transfer` | B17 | 200, 400, 401, 403, 404, 409, 422 |
