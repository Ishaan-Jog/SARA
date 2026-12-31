import { useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Camera, Check, CircleDot, RotateCcw } from "lucide-react";
import { api } from "../../lib/api";
import { useI18n, type TKey } from "../../lib/i18n";
import { fmtDate, fmtDateTime } from "../../lib/format";
import type { Complaint } from "../../lib/types";
import { Button, ErrorNote, Spinner, StatusBadge, useLoad } from "../../components/ui";
import { AuthImage } from "../../components/Evidence";
import { FollowupReplies, MissingQuestions } from "../../components/CitizenExtras";

/**
 * Timeline built only from fields the API returns. Stages a complaint has not
 * reached are not shown, and no progress is invented.
 */
function timeline(c: Complaint, t: (k: TKey) => string) {
  const items: { label: string; at?: string | null; current?: boolean }[] = [{ label: t("tl_submitted"), at: c.created_at }];
  if (c.status === "Pending") items.push({ label: t("tl_review"), current: true });
  else items.push({ label: `${t("tl_assigned")} ${c.department}`, at: c.created_at, current: c.status === "Assigned" });
  if (c.escalated_at) items.push({ label: t("tl_escalated"), at: c.escalated_at });
  if (c.status === "In Progress") items.push({ label: t("tl_progress"), current: true });
  if (c.status === "Reopened") items.push({ label: t("tl_reopened"), current: true });
  if (c.status === "Resolved" || c.status === "Closed") items.push({ label: t("tl_resolved"), at: c.resolved_at, current: c.status === "Resolved" });
  if (c.status === "Closed") items.push({ label: t("tl_closed"), current: true });
  return items;
}

export function ComplaintDetail() {
  const { id } = useParams();
  const { t, lang, status } = useI18n();
  const { data: c, error, loading, reload, setData } = useLoad(() => api.complaint(Number(id)), [id]);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState<"yes" | "no" | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  async function act(kind: "yes" | "no") {
    setBusy(kind);
    setActionError(null);
    try {
      const updated = kind === "yes" ? await api.confirmResolution(c!.id) : await api.reopen(c!.id);
      setData(updated); // show the status the API returned, not a local guess
      setDone(kind === "yes" ? t("closed_thanks") : t("reopened_msg"));
      setConfirming(false);
    } catch (err) {
      setActionError((err as Error).message);
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="mx-auto max-w-4xl px-4 py-8">
      <Link to="/my" className="inline-flex items-center gap-1 font-medium text-primary hover:underline"><ArrowLeft className="size-4" aria-hidden />{t("detail_back")}</Link>
      {loading && <Spinner label={t("loading")} />}
      {error && <div className="mt-6"><ErrorNote message={error} onRetry={reload} retryLabel={t("retry")} /></div>}
      {c && (
        <>
          <div className="mt-5 flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="font-bold tabular-nums text-muted">#{c.id}</p>
              <h1 className="text-3xl font-bold text-navy">{c.title}</h1>
            </div>
            <StatusBadge status={c.status} label={status(c.status)} />
          </div>

          {done && <p role="status" className="mt-5 flex items-center gap-2 rounded-md bg-success-soft px-4 py-3 font-medium text-success"><Check className="size-4" aria-hidden />{done}</p>}

          {c.status === "Resolved" && (
            <section className="mt-6 rounded-[var(--radius-panel)] border-2 border-saffron bg-saffron-soft/60 p-5" aria-labelledby="ask-resolved">
              <h2 id="ask-resolved" className="text-xl font-semibold text-navy">{t("ask_resolved")}</h2>
              {c.resolution_note && <p className="mt-2"><span className="text-muted">{t("detail_note")}: </span>{c.resolution_note}</p>}
              {!confirming ? (
                <div className="mt-4 flex flex-wrap gap-3">
                  <Button onClick={() => act("yes")} busy={busy === "yes"}><Check className="size-4" aria-hidden />{t("yes_resolved")}</Button>
                  <Button variant="secondary" onClick={() => setConfirming(true)}><RotateCcw className="size-4" aria-hidden />{t("no_resolved")}</Button>
                </div>
              ) : (
                <div className="mt-4 rounded-md bg-white p-4">
                  <p>{t("dispute_confirm")}</p>
                  <div className="mt-3 flex flex-wrap gap-3">
                    <Button variant="danger" onClick={() => act("no")} busy={busy === "no"}>{t("dispute_yes")}</Button>
                    <Button variant="ghost" onClick={() => setConfirming(false)}>{t("cancel")}</Button>
                  </div>
                </div>
              )}
              {actionError && <div className="mt-3"><ErrorNote message={actionError} /></div>}
            </section>
          )}

          {(c.missing_fields?.length ?? 0) > 0 && c.status !== "Closed" && <MissingQuestions complaintId={c.id} onSaved={() => { setDone(t("q_saved")); reload(); }} />}
          <FollowupReplies complaintId={c.id} />

          <CitizenPhotos complaintId={c.id} canAdd={c.status !== "Closed"} />

          <div className="mt-6 grid gap-6 md:grid-cols-[1.4fr_1fr]">
            <section className="rounded-[var(--radius-panel)] border border-line bg-white p-5">
              <p className="whitespace-pre-line">{c.description}</p>
              <dl className="mt-5 grid grid-cols-[auto_1fr] gap-x-5 gap-y-2 border-t border-line pt-4">
                <dt className="text-muted">{t("f_department")}</dt><dd>{c.department}</dd>
                <dt className="text-muted">{t("detail_location")}</dt><dd>{[c.location.locality, c.location.taluka, c.location.pincode].filter(Boolean).join(", ")}</dd>
                <dt className="text-muted">{t("f_urgency")}</dt><dd>{c.urgency} / 5</dd>
                <dt className="text-muted">{t("success_date")}</dt><dd>{fmtDate(c.created_at, lang)}</dd>
                {c.sla_deadline && !["Resolved", "Closed"].includes(c.status) && <><dt className="text-muted">{t("detail_deadline")}</dt><dd>{fmtDateTime(c.sla_deadline, lang)}</dd></>}
                {c.resolution_note && c.status !== "Resolved" && <><dt className="text-muted">{t("detail_note")}</dt><dd>{c.resolution_note}</dd></>}
              </dl>
            </section>
            <section className="rounded-[var(--radius-panel)] border border-line bg-white p-5" aria-labelledby="progress">
              <h2 id="progress" className="text-lg font-semibold">{t("detail_progress")}</h2>
              <ol className="mt-4 space-y-0">
                {timeline(c, t).map((s, i, all) => (
                  <li key={i} className="relative flex gap-3 pb-5 last:pb-0">
                    {i < all.length - 1 && <span className="absolute left-[0.55rem] top-5 h-full w-px bg-line" aria-hidden />}
                    {s.current
                      ? <CircleDot className="relative size-5 shrink-0 text-primary" aria-hidden />
                      : <span className="relative mt-0.5 flex size-4.5 shrink-0 items-center justify-center rounded-full bg-success text-white"><Check className="size-3" aria-hidden /></span>}
                    <div>
                      <p className={s.current ? "font-semibold text-navy" : ""}>{s.label}</p>
                      {s.at && <p className="text-sm text-muted">{fmtDateTime(s.at, lang)}</p>}
                    </div>
                  </li>
                ))}
              </ol>
            </section>
          </div>
        </>
      )}
    </div>
  );
}

/** Repair-evidence outcome in plain words, the photos, and "add a photo of the problem". */
function CitizenPhotos({ complaintId, canAdd }: { complaintId: number; canAdd: boolean }) {
  const { t } = useI18n();
  const ev = useLoad(() => api.evidence(complaintId), [complaintId]);
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ text: string; error?: boolean } | null>(null);
  const latest = ev.data?.reviews[0];
  const line = !latest ? null
    : latest.status === "pending" ? t("ev_pending")
    : latest.status === "approved" ? t("ev_approved")
    : latest.status === "rejected" ? t("ev_rejected")
    : t("ev_plausible");

  async function add(file: File) {
    setBusy(true);
    setMsg(null);
    try {
      await api.uploadEvidence(complaintId, "before", file);
      setMsg({ text: t("ev_added") });
      ev.reload();
    } catch (e) {
      setMsg({ text: (e as Error).message, error: true });
    } finally {
      setBusy(false);
    }
  }

  if (!ev.data) return null;
  return (
    <section className="mt-6 rounded-[var(--radius-panel)] border border-line bg-white p-5" aria-labelledby="photos">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="photos" className="text-lg font-semibold">{t("ev_title")}</h2>
        {canAdd && (
          <>
            <input ref={input} type="file" accept="image/jpeg,image/png,image/webp" capture="environment" className="sr-only" aria-label={t("ev_add_before")}
              onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) void add(f); }} />
            <Button variant="secondary" size="sm" busy={busy} onClick={() => input.current?.click()}><Camera className="size-4" aria-hidden />{t("ev_add_before")}</Button>
          </>
        )}
      </div>
      {line && <p className="mt-2 rounded-md bg-sky px-3 py-2 text-primary">{line}</p>}
      {msg && <p role="status" className={`mt-2 text-sm ${msg.error ? "text-critical-dark" : "text-success"}`}>{msg.text}</p>}
      {ev.data.photos.length > 0 && (
        <ul className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
          {ev.data.photos.map((p) => (
            <li key={p.id}>
              <AuthImage photo={p} className="aspect-[4/3] w-full rounded-md" />
              <p className="mt-1 text-sm text-muted">{p.kind === "before" ? t("ev_before") : t("ev_after")}</p>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

