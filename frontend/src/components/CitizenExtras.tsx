import { useState, type FormEvent } from "react";
import { Link, useLocation } from "react-router-dom";
import { CloudOff, MessageCircleQuestion, Send } from "lucide-react";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useI18n } from "../lib/i18n";
import { usePendingSubmissions } from "../lib/pending";
import { fmtDateTime } from "../lib/format";
import type { Followup, PolicyQuestion } from "../lib/types";
import { Button, inputClass, useLoad } from "./ui";

/** Extension 05: reports confirmed while offline, shown on every citizen page until they are sent. */
export function PendingBanner() {
  const { t } = useI18n();
  const { user } = useAuth();
  const { items, sent, busy, sendAll } = usePendingSubmissions(user?.role === "citizen" ? "id:" + user.id : undefined, user?.username);
  const onChat = useLocation().pathname === "/report"; // the chat shows its own waiting screen
  const waiting = onChat ? [] : items.filter((i) => !i.error);
  if (!waiting.length && !items.some((i) => i.error) && !sent.length) return null;
  const failed = items.filter((i) => i.error);
  return (
    <div className="border-b border-line bg-warning-soft">
      <div className="mx-auto max-w-6xl space-y-1 px-4 py-2.5 text-sm" role="status">
        {waiting.length > 0 && (
          <p className="flex flex-wrap items-center gap-2 text-ink">
            <CloudOff className="size-4 text-warning" aria-hidden />
            <span className="font-semibold">{waiting.length} {waiting.length === 1 ? t("pending_banner_one") : t("pending_banner")}.</span>
            <span className="text-muted">{t("pending_body")}</span>
            <Button size="sm" variant="secondary" busy={busy} onClick={() => void sendAll()}>{t("pending_try")}</Button>
          </p>
        )}
        {failed.map((f) => (
          <p key={f.draftId} className="text-critical-dark">
            {t("pending_failed")}: “{f.title}”. {f.error}{" "}
            <Link className="font-semibold underline" to={`/report?draft=${f.draftId}`}>{t("pending_edit")}</Link>
          </p>
        ))}
        {sent.map((c) => (
          <p key={c.id} className="text-success">
            {t("pending_sent")} <Link className="font-bold underline" to={`/my/${c.id}`}>#{c.id}</Link>.
          </p>
        ))}
      </div>
    </div>
  );
}

/** Extension 05: what SARA is waiting for the citizen to answer, with a reply box. */
export function FollowupReplies({ complaintId, onReplied }: { complaintId?: number; onReplied?: () => void }) {
  const { t } = useI18n();
  const list = useLoad(() => api.myFollowups());
  const items = (list.data ?? []).filter((f) => complaintId === undefined || f.complaint_id === complaintId);
  // One reply answers every open question on a complaint.
  const byComplaint = [...new Map(items.map((f) => [f.complaint_id, f])).values()];
  if (!byComplaint.length) return null;
  return (
    <section className="mt-6 rounded-[var(--radius-panel)] border-2 border-primary/40 bg-sky/60 p-5" aria-labelledby="fu-title">
      <h2 id="fu-title" className="flex items-center gap-2 text-xl font-semibold text-navy">
        <MessageCircleQuestion className="size-5 text-primary" aria-hidden />{t("fu_title")}
      </h2>
      <ul className="mt-3 space-y-4">
        {byComplaint.map((f) => <Reply key={f.id} f={f} showLink={complaintId === undefined} onDone={() => { list.reload(); onReplied?.(); }} />)}
      </ul>
    </section>
  );
}

function Reply({ f, showLink, onDone }: { f: Followup; showLink: boolean; onDone: () => void }) {
  const { t, lang } = useI18n();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  async function send(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.replyFollowup(f.complaint_id, text.trim());
      setDone(true);
      window.setTimeout(onDone, 1500);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <li className="rounded-md bg-white p-4">
      <p className="font-semibold">
        {showLink && <Link className="mr-2 text-primary hover:underline" to={`/my/${f.complaint_id}`}>#{f.complaint_id}</Link>}
        {f.reason === "missing_info" ? t("fu_missing_info") : t("fu_confirm_resolution")}
      </p>
      {showLink && f.title && <p className="text-sm text-muted">{f.title}</p>}
      {f.reminder_count > 0 && <p className="text-sm text-muted">{f.reminder_count} {t("fu_reminders")}{f.last_notified_at ? `, ${fmtDateTime(f.last_notified_at, lang)}` : ""}</p>}
      {done ? (
        <p role="status" className="mt-2 font-medium text-success">{t("fu_sent")}</p>
      ) : f.reason === "confirm_resolution" && showLink ? (
        <Link className="mt-2 inline-block font-semibold text-primary hover:underline" to={`/my/${f.complaint_id}`}>{t("fu_open")}</Link>
      ) : (
        <form onSubmit={send} className="mt-2 flex flex-col gap-2 sm:flex-row">
          <label className="sr-only" htmlFor={`fu-${f.id}`}>{t("fu_placeholder")}</label>
          <input id={`fu-${f.id}`} className={inputClass} placeholder={t("fu_placeholder")} maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} />
          <Button type="submit" busy={busy} disabled={!text.trim()}><Send className="size-4" aria-hidden />{t("fu_send")}</Button>
        </form>
      )}
      {error && <p className="mt-2 text-sm text-critical-dark">{error}</p>}
    </li>
  );
}

/** Extension 01: questions a new policy version added for this complaint, asked only if missing. */
export function MissingQuestions({ complaintId, onSaved }: { complaintId: number; onSaved: () => void }) {
  const { t } = useI18n();
  const q = useLoad(() => api.questions(complaintId), [complaintId]);
  const [values, setValues] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const questions = q.data?.questions ?? [];
  if (saved) return <p role="status" className="mt-6 rounded-md bg-success-soft px-4 py-3 font-medium text-success">{t("q_saved")}</p>;
  if (!questions.length) return null;

  const value = (question: PolicyQuestion) => {
    const raw = values[question.field_id] ?? "";
    if (question.field_type === "integer") return raw === "" ? null : Number(raw);
    if (question.field_type === "boolean") return raw === "" ? null : raw === "true";
    return raw;
  };

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setFailure(null);
    try {
      const answers = Object.fromEntries(questions.map((x) => [x.field_id, value(x)]).filter(([, v]) => v !== null && v !== ""));
      const result = await api.saveAnswers(complaintId, answers);
      setErrors(result.invalid_fields);
      if (result.ready) { setSaved(true); onSaved(); } else q.reload();
    } catch (err) {
      setFailure((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="mt-6 rounded-[var(--radius-panel)] border-2 border-saffron bg-saffron-soft/60 p-5" aria-labelledby="q-title">
      <h2 id="q-title" className="text-xl font-semibold text-navy">{t("q_title")}</h2>
      <p className="mt-1 text-muted">{t("q_body")}</p>
      <form onSubmit={save} className="mt-4 space-y-4">
        {questions.map((x) => {
          const id = `q-${x.field_id}`;
          const err = errors[x.field_id] ?? x.error ?? null;
          const set = (v: string) => setValues({ ...values, [x.field_id]: v });
          return (
            <div key={x.field_id}>
              <label htmlFor={id} className="block font-medium">{x.prompt}</label>
              {x.field_type === "enum" ? (
                <select id={id} required className={`${inputClass} mt-1`} value={values[x.field_id] ?? ""} onChange={(e) => set(e.target.value)}>
                  <option value="" disabled>{t("q_choose")}</option>
                  {x.choices?.map((c) => <option key={c} value={c}>{c}</option>)}
                </select>
              ) : x.field_type === "boolean" ? (
                <select id={id} required className={`${inputClass} mt-1`} value={values[x.field_id] ?? ""} onChange={(e) => set(e.target.value)}>
                  <option value="" disabled>{t("q_choose")}</option>
                  <option value="true">{t("q_yes")}</option>
                  <option value="false">{t("q_no")}</option>
                </select>
              ) : x.field_type === "integer" ? (
                <input id={id} required type="number" inputMode="numeric" min={x.min} max={x.max} step={1} className={`${inputClass} mt-1 w-40`}
                  value={values[x.field_id] ?? ""} onChange={(e) => set(e.target.value)} />
              ) : (
                <input id={id} required maxLength={300} className={`${inputClass} mt-1`} value={values[x.field_id] ?? ""} onChange={(e) => set(e.target.value)} />
              )}
              {x.field_type === "integer" && x.min !== undefined && <p className="mt-1 text-sm text-muted">{x.min}–{x.max}</p>}
              {err && <p className="mt-1 text-sm text-critical-dark">{err}</p>}
            </div>
          );
        })}
        {failure && <p className="text-sm text-critical-dark">{failure}</p>}
        <Button type="submit" busy={busy}>{t("q_save")}</Button>
      </form>
    </section>
  );
}
