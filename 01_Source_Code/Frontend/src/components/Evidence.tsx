import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Camera, CheckCircle2, HelpCircle, ImageOff, MapPin, ScanSearch, Sparkles } from "lucide-react";
import { api } from "../lib/api";
import { fmtDateTime } from "../lib/format";
import type { EvidenceBundle, EvidencePhoto, EvidenceReview, EvidenceStatus, EvidenceVerdict } from "../lib/types";
import { Badge, Button, ErrorNote, inputClass } from "./ui";

export const verdictMeta: Record<EvidenceVerdict, { label: string; tone: "success" | "critical" | "warning" }> = {
  plausible: { label: "Plausible repair", tone: "success" },
  needs_review: { label: "Needs human review", tone: "critical" },
  more_evidence: { label: "More evidence needed", tone: "warning" },
};
export const statusLabel: Record<EvidenceStatus, string> = {
  not_required: "No review needed (advisory)",
  pending: "Waiting for a reviewer",
  approved: "Approved by a reviewer",
  rejected: "Rejected by a reviewer",
};

/** Loads a protected photo with the bearer token. */
export function AuthImage({ photo, className = "" }: { photo: EvidencePhoto; className?: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    let made: string | null = null;
    api.evidenceImage(photo.image_url)
      .then((u) => { made = u; if (live) setUrl(u); else URL.revokeObjectURL(u); })
      .catch(() => live && setFailed(true));
    return () => { live = false; if (made) URL.revokeObjectURL(made); };
  }, [photo.image_url]);
  if (failed) return <div className={`flex items-center justify-center bg-page text-muted ${className}`}><ImageOff className="size-6" aria-label="Photo unavailable" /></div>;
  if (!url) return <div className={`animate-pulse bg-page ${className}`} aria-hidden />;
  return <img src={url} alt={`${photo.kind} photo #${photo.id}`} className={`object-cover ${className}`} />;
}

function PhotoCard({ photo }: { photo: EvidencePhoto }) {
  return (
    <figure className="overflow-hidden rounded-md border border-line bg-white">
      <AuthImage photo={photo} className="aspect-[4/3] w-full" />
      <figcaption className="space-y-0.5 px-3 py-2 text-sm">
        <p className="font-medium">{photo.kind === "before" ? "Before" : "After"} photo #{photo.id} <span className="font-normal text-muted">by {photo.uploader_role}</span></p>
        <p className="text-muted">{photo.taken_at ? `Taken ${fmtDateTime(photo.taken_at)}` : "No capture time"}</p>
        <p className="flex items-center gap-1 text-muted"><MapPin className="size-3.5" aria-hidden />{photo.has_location ? "Has location" : "No location data"}</p>
      </figcaption>
    </figure>
  );
}

const COLUMNS = [
  { key: "matched", title: "What matched", icon: CheckCircle2, tone: "text-success", border: "border-success/30" },
  { key: "suspicious", title: "Looks suspicious", icon: AlertTriangle, tone: "text-critical-dark", border: "border-critical/40" },
  { key: "uncertain", title: "Still uncertain", icon: HelpCircle, tone: "text-warning", border: "border-warning/40" },
] as const;

export function ReviewResult({ review }: { review: EvidenceReview }) {
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={verdictMeta[review.verdict].tone}>{verdictMeta[review.verdict].label}</Badge>
        <span className="text-sm text-muted">{statusLabel[review.status]}, checked {fmtDateTime(review.created_at)}</span>
      </div>
      {review.findings && (
        <div className="grid gap-3 lg:grid-cols-3">
          {COLUMNS.map(({ key, title, icon: Icon, tone, border }) => (
            <div key={key} className={`rounded-md border ${border} p-3`}>
              <p className={`flex items-center gap-1.5 font-semibold ${tone}`}><Icon className="size-4" aria-hidden />{title}</p>
              <ul className="mt-2 space-y-1.5 text-[0.95rem]">
                {review.findings![key].length === 0 && <li className="text-muted">Nothing.</li>}
                {review.findings![key].map((f) => <li key={f.code}>{f.text}</li>)}
              </ul>
            </div>
          ))}
        </div>
      )}
      {review.explanation && (
        <div className="rounded-md bg-sky px-3 py-2 text-sm">
          <p className="flex items-center gap-1.5 font-semibold text-primary"><Sparkles className="size-4" aria-hidden />AI description{review.explanation_model ? ` (${review.explanation_model})` : ""}</p>
          <p className="mt-1">{review.explanation.changed}</p>
          {review.explanation.concerns.length > 0 && <p className="mt-1 text-muted">Concerns: {review.explanation.concerns.join("; ")}</p>}
          <p className="mt-1 text-muted">A description of the photos only. It does not decide the result.</p>
        </div>
      )}
      {review.review_note && <p className="text-sm"><span className="text-muted">Reviewer's note: </span>{review.review_note}</p>}
    </div>
  );
}

/** Officer case view: upload before/after photos, run the checks, and (admins) decide pending reviews. */
export function EvidencePanel({ complaintId, isAdmin, onChange }: { complaintId: number; isAdmin: boolean; onChange: () => void }) {
  const [data, setData] = useState<EvidenceBundle | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const inputs = { before: useRef<HTMLInputElement>(null), after: useRef<HTMLInputElement>(null) };

  const load = () => api.evidence(complaintId).then(setData).catch((e: Error) => setError(e.message));
  useEffect(() => { void load(); }, [complaintId]); // eslint-disable-line react-hooks/exhaustive-deps

  async function run(label: string, action: () => Promise<unknown>) {
    setBusy(label);
    setError(null);
    try {
      await action();
      await load();
      onChange();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  const latest = data?.reviews[0];
  const before = data?.photos.filter((p) => p.kind === "before").at(-1);
  const after = data?.photos.filter((p) => p.kind === "after").at(-1);

  return (
    <div className="space-y-4">
      <p className="text-sm text-muted">{data?.label ?? "Automated checks are advisory. They cannot prove that a repair happened."}</p>
      <div className="grid gap-3 sm:grid-cols-2">
        {(["before", "after"] as const).map((kind) => {
          const photo = kind === "before" ? before : after;
          return (
            <div key={kind}>
              {photo ? <PhotoCard photo={photo} /> : (
                <div className="flex aspect-[4/3] items-center justify-center rounded-md border border-dashed border-line bg-page text-muted">No {kind} photo yet</div>
              )}
              <input ref={inputs[kind]} type="file" accept="image/jpeg,image/png,image/webp" capture="environment" className="sr-only"
                aria-label={`Add ${kind} photo`}
                onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) void run(kind, () => api.uploadEvidence(complaintId, kind, f)); }} />
              <Button variant="secondary" size="sm" className="mt-2" busy={busy === kind} onClick={() => inputs[kind].current?.click()}>
                <Camera className="size-4" aria-hidden />{photo ? `Replace ${kind} photo` : `Add ${kind} photo`}
              </Button>
            </div>
          );
        })}
      </div>
      <Button onClick={() => run("assess", () => api.assessEvidence(complaintId))} busy={busy === "assess"} disabled={!after}>
        <ScanSearch className="size-4" aria-hidden />Check the evidence
      </Button>
      {error && <ErrorNote message={error} />}
      {latest && <ReviewResult review={latest} />}
      {latest?.status === "pending" && (
        isAdmin ? (
          <div className="rounded-md border border-line p-3">
            <label className="block text-sm font-medium" htmlFor="ev-note">Reviewer decision (recorded under your name)</label>
            <textarea id="ev-note" rows={2} className={`${inputClass} mt-1`} value={note} onChange={(e) => setNote(e.target.value)}
              placeholder="What you checked and why" />
            <div className="mt-2 flex flex-wrap gap-2">
              <Button size="sm" busy={busy === "approve"} disabled={note.trim().length < 5}
                onClick={() => run("approve", () => api.decideEvidence(latest.id, "approve", note.trim()).then(() => setNote("")))}>Approve evidence</Button>
              <Button size="sm" variant="danger" busy={busy === "reject"} disabled={note.trim().length < 5}
                onClick={() => run("reject", () => api.decideEvidence(latest.id, "reject", note.trim()).then(() => setNote("")))}>Reject evidence</Button>
            </div>
            <p className="mt-2 text-xs text-muted">The person who uploaded the after photo or asked for this check cannot decide it.</p>
          </div>
        ) : <p className="text-sm text-muted">An administrator will review this evidence. The case cannot be marked resolved until then.</p>
      )}
    </div>
  );
}
