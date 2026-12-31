# Extension 04 · Field verification and anti-spoofing

When an officer reports a repair, SARA compares the before and after photos, their capture time and location, the complaint time and every photo already stored. It shows the officer **what matched, what looks suspicious and what remains uncertain**. Anything doubtful goes to a human reviewer, and a case with evidence under review (or rejected) cannot be marked resolved. An automated result is never proof of a repair: the citizen still confirms closure.

## Checks

| Check | How | Result |
|---|---|---|
| Reused file | SHA-256 of the uploaded bytes equals another stored photo | Suspicious |
| Reused or cropped picture | 64-bit perceptual hash (DCT pHash) plus hashes of centre and corner crops; ≤ 8 of 64 bits from a photo on another complaint | Suspicious, with the photo and complaint it resembles |
| What changed | Before vs after hash: ≤ 5 bits = no visible change (suspicious); 6–25 = same scene changed (matched); ≥ 26 = different scene (uncertain) | Explained in words |
| Location | EXIF GPS of before and after: ≤ 150 m matched, > 500 m suspicious, in between or missing uncertain | Distance shown, coordinates never shown |
| Time | EXIF capture time vs complaint time and before photo; missing = uncertain | "Taken before the complaint" is suspicious |
| Clarity | Size, sharpness (Laplacian variance), brightness | Unclear = ask for more evidence, explicitly "not a sign of cheating" |

Verdict: any suspicious finding → **needs review**; otherwise any uncertain finding → **more evidence needed** (also reviewed by a person); otherwise **plausible** (advisory). With an OpenAI key and a policy that allows external AI, a model also describes the visible change in words. That description never changes the verdict, and the model sees only the two photos and the category name.

Privacy: stored photos are re-encoded without EXIF, so GPS and device data never leave the server; staff see "has location" and distances only. Langfuse traces (`field-verification`) carry finding codes, never images or text.

## API

- `POST /complaints/{id}/evidence` (multipart `kind` = before/after, `photo`): officers in scope and admins; the complaint's citizen may add a before photo.
- `GET /complaints/{id}/evidence`: photos and reviews (citizens see outcomes only); `GET /evidence/{id}/image`: the sanitized JPEG.
- `POST /complaints/{id}/evidence/assess`: staff; runs the checks on the latest after photo, writes an `evidence-agent` AI audit entry, and queues a review-queue notice when a person must look.
- `GET /evidence-reviews?status=pending` and `POST /evidence-reviews/{id}/decision` (`approve`/`reject` with a note): admins only. The person who uploaded the after photo or asked for the check cannot decide it.
- `PATCH /complaints/{id}/status` to Resolved returns 409 while the latest review is pending or rejected. Cases without evidence behave as before.

Tables: `field_evidence`, `evidence_reviews` ([sql/012_field_evidence.sql](sql/012_field_evidence.sql)). Existing Docker volumes: `docker compose --env-file .env.docker exec db sh /bootstrap/migrate.sh` (now also applies 011 and 012).

## Demo (about 3 minutes)

1. Create sample photos right before the demo, so their capture times come after the complaint (or use your own phone photos):
   `docker compose --env-file .env.docker exec api python scripts/make_evidence_samples.py /tmp/samples`, then copy them to your PC with `docker compose --env-file .env.docker cp api:/tmp/samples ./evidence_samples` (rebuild the api image first so it has the script), or run `python scripts/make_evidence_samples.py evidence_samples` with Python and Pillow installed.
2. As an officer, open a water case in the frontend → step 6 **Repair evidence** → add `before.jpg` and `after_repaired.jpg` → **Check the evidence**. Result: **Plausible repair**, with five matched facts.
3. Open a second case → add `after_cropped.jpg` (a crop of the first case's after photo, metadata removed) → **Check the evidence**. Result: **Needs human review**: "looks like photo #2 from complaint #1 (cropped from it)", plus missing time and location listed as uncertain, not as cheating. Try **Mark resolved**: blocked, "waiting for human review".
4. Sign in as an admin → **Evidence review** → open the case → reject or approve with a note. The decision appears in the audit trail.
5. Optional: `after_far.jpg` (6 km away) or `after_old.jpg` (captured last month) show the location and time checks.

## Limits

Perceptual hashing catches re-saved, resized and roughly centre- or corner-cropped copies, not heavy edits, mirrored images or a new photo of an old repair elsewhere. Two honest photos of the same spot from the same angle can look alike, which is why a match goes to a person rather than being treated as proof. HEIC photos need converting to JPEG first. The complaint has no coordinates, so location is checked between the two photos only.
