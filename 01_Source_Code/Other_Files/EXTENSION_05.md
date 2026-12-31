# Extension 05 · Silent citizens and poor connectivity

An unfinished report is saved on the server as the citizen talks, and they can resume it later from any device. A confirmed report is kept on the device until the server has it: if the connection drops, it is retried when the device reconnects, and a retry always gives the same single grievance and reference number. When a citizen does not reply to a question, SARA sends reminders and then asks a person to step in (urgent cases sooner). Silence never closes a complaint or counts as agreement that it is fixed.

## Drafts and retried submission

- The chat autosaves (about a second after each change) with `POST /drafts` (the browser chooses the draft ID, so a resend is harmless), then `PATCH /drafts/{id}`. The draft holds the conversation, the answers so far and the intake preview. The header shows "Draft saved", or "Not saved yet: no connection".
- **My complaints → Unfinished reports** lists drafts with what is still needed. **Continue** opens `/report?draft=…`, which restores the conversation and asks the next question; **Discard** calls `POST /drafts/{id}/discard`.
- **Confirm and submit** first writes the submission to this device (localStorage, per user: draft ID, a fixed `Idempotency-Key` and the final payload), then sends: create-or-get the draft, update it, then `POST /drafts/{id}/submit` with the key. Without a connection, the citizen sees **Waiting for a connection**, and a banner on every citizen page shows reports still to send. It retries on the browser's `online` event, every 20 seconds, and on **Try now**. On success it shows the reference number.
- The server returns the same complaint for the same key, or for a draft that was already submitted (201 the first time, 200 after). The draft carries the intake preview's `report_id`, so the Extension 02 checks still apply: the preview must be the citizen's own, under 24 hours old, and any review flag carries through. A preview older than 24 hours is renewed automatically on retry.

## Follow-ups (silent citizens)

- Staff ask from the case view (**Waiting for the citizen**): missing information or confirm the repair, the first reminder time, and an urgent flag (pre-ticked for urgency 4–5). Only the case's own department (or an admin) can ask.
- `POST /followups/scan` (admin, optional `as_of` for a simulated clock) sends due reminders (`followup_reminder_*` to the citizen). When reminders run out it sets **Needs a person** and notifies a supervisor (urgent) or the review queue. Urgent cases go to a person after **one** unanswered reminder; others after `max_reminders` (default 2). The complaint's status never changes.
- Citizens see **SARA is waiting for your reply** on My complaints and on the complaint page, and reply in a text box (`POST /followups/{id}/answered` with a message, which is added to the audit trail). Answering the policy questions answers a "missing information" follow-up; confirming or disputing a resolution answers a "confirm the repair" follow-up. Only the citizen who filed the complaint can reply.
- **Silent citizens** (staff page): every follow-up with status and reminders. Admins get a clock with +1 day and +3 days buttons and **Process due follow-ups**, plus a log of what each run did.

Fixed in this round: any citizen could mark another citizen's follow-ups answered; officers could open follow-ups on, and list, other departments' complaints.

## Demo check (about 4 minutes)

1. As a citizen, start a report in the chat, then leave. **My complaints → Unfinished reports → Continue** resumes it.
2. Finish the chat. Turn the network off (browser DevTools → Network → Offline, or airplane mode) and press **Confirm and submit**: **Waiting for a connection**. **Try now** still waits.
3. Turn the network back on: the report is sent by itself and shows one reference number. My complaints shows one complaint.
4. As the water officer, open the case → **Waiting for the citizen** → remind "Now (for a demo)" → **Send to the citizen**.
5. As an admin, open **Silent citizens**. After a minute press **Now**, then **Process due follow-ups** (reminder 1), **+1 day** → process (reminder 2, or **Needs a person** if urgent), **+1 day** → process (**Needs a person**). The case is still open.
6. As the citizen, reply in **SARA is waiting for your reply**. The follow-up shows Answered and the reply is in the case's audit trail.

Tests: [tests/test_extension05.py](tests/test_extension05.py) and [tests/test_drafts.py](tests/test_drafts.py).
