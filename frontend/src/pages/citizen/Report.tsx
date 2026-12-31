import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Check, CloudOff, Copy, Pencil, RotateCcw, Send, ShieldCheck, Sparkles } from "lucide-react";
import { api, ApiError } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { addPending, isOffline, newId, onPendingSent, removePending, sendPending, type PendingSubmission } from "../../lib/pending";
import { useI18n, type Lang, type TKey } from "../../lib/i18n";
import { ListenButton } from "../../components/ListenButton";
import { parseAnswer, type PlaceField } from "../../lib/parseAnswer";
import { fmtDate } from "../../lib/format";
import type { Category, Complaint, ComplaintCreate, Department, Preview } from "../../lib/types";
import { VoiceRecorder } from "../../components/VoiceRecorder";
import { Button, ErrorNote, Field, StatusBadge, inputClass, useLoad } from "../../components/ui";

/** rejected: a message SARA declined (not a civic complaint); it is shown but never used.
 *  answer: the citizen's reply to one of SARA's questions ("Which taluka?"); it fills that
 *  field and is kept out of the complaint text. */
type Msg = { id: number; from: "sara" | "citizen"; text: string; at: Date; lang: Lang; rejected?: boolean; answer?: boolean };

/** Longest complaint the server keeps (app.schemas.DESCRIPTION_MAX). Never cut silently. */
const DESCRIPTION_MAX = 4000;
const REJECT_CODES = ["NEEDS_DETAILS", "TOO_SHORT", "ABUSIVE", "NOT_A_COMPLAINT", "OFF_TOPIC"] as const;
type FieldKey = "category_code" | "locality" | "taluka" | "pincode" | "urgency" | "title" | "description";

/** Values the citizen gave in answer to a direct question. They win over the AI draft. */
type Answers = Partial<Record<FieldKey, string | number | null>>;

const ORDER: FieldKey[] = ["category_code", "locality", "taluka", "pincode", "urgency"];
const ASK: Record<FieldKey, TKey> = {
  category_code: "ask_category", locality: "ask_locality", taluka: "ask_taluka", pincode: "ask_pincode",
  urgency: "ask_urgency", title: "ask_title", description: "ask_description",
};

export function Report() {
  const { t, tIn, lang } = useI18n();
  const catalog = useLoad(() => Promise.all([api.categories(), api.departments()]));
  const [messages, setMessages] = useState<Msg[]>(() => [{ id: 0, from: "sara", text: t("chat_greeting"), at: new Date(), lang }]);
  const [input, setInput] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [answers, setAnswers] = useState<Answers>({});
  const [skipped, setSkipped] = useState<Set<FieldKey>>(new Set());
  const [asking, setAsking] = useState<FieldKey | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ text: string; tone: "info" | "error" } | null>(null);
  const [editing, setEditing] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [created, setCreated] = useState<Complaint | null>(null);
  const nextId = useRef(1);
  const listEnd = useRef<HTMLLIElement>(null);
  // Extension 05: the unfinished report is saved on the server as the citizen talks.
  const username = useAuth().user?.username ?? "citizen";
  const [params, setParams] = useSearchParams();
  const [draftId, setDraftId] = useState<string | null>(null);
  const draftCreated = useRef(false);
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "offline">("idle");
  const [queued, setQueued] = useState<PendingSubmission | null>(null);
  const [retrying, setRetrying] = useState(false);
  const chatLang = lang;

  const [categories, departments] = catalog.data ?? [[], []] as [Category[], Department[]];
  const pickable = useMemo(() => {
    const official = categories.filter((c) => /^C\d{3}$/.test(c.code));
    return (official.length ? official : categories).slice().sort((a, b) => a.name.localeCompare(b.name));
  }, [categories]);

  const say = (from: Msg["from"], text: string, answer = false, responseLang = chatLang) =>
    setMessages((m) => [...m, { id: nextId.current++, from, text, at: new Date(), lang: responseLang, ...(answer ? { answer } : {}) }]);

  useEffect(() => {
    // Newer browsers return a Promise from scrollIntoView; an effect must return nothing.
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    void listEnd.current?.scrollIntoView({ behavior: reduce ? "instant" : "smooth", block: "end" });
  }, [messages, busy]);

  const citizenText = messages.filter((m) => m.from === "citizen" && !m.rejected).map((m) => m.text).join("\n");
  // The complaint in the citizen's own words, exactly as typed: every accepted message,
  // in order, without refused messages ("hi") or answers to SARA's questions.
  const complaintText = messages.filter((m) => m.from === "citizen" && !m.rejected && !m.answer).map((m) => m.text).join("\n");

  // Merge: the citizen's direct answers override the AI draft; their own words fill the description.
  const details = useMemo(() => {
    const d = preview?.draft;
    const pick = <T,>(k: FieldKey, fromDraft: T | null | undefined) =>
      (answers[k] !== undefined ? answers[k] : fromDraft ?? null) as T | null;
    const category_code = pick<string>("category_code", d?.category_code);
    const category = categories.find((c) => c.code === category_code) ?? null;
    return {
      category_code,
      category,
      department: category ? departments.find((x) => x.id === category.department_id)?.name ?? null : null,
      title: pick<string>("title", d?.title) ?? category?.name ?? null,
      // The citizen's own words, never the AI's version (that is kept separately).
      description: pick<string>("description", complaintText || null),
      locality: pick<string>("locality", d?.location.locality),
      taluka: pick<string>("taluka", d?.location.taluka),
      pincode: pick<string>("pincode", d?.location.pincode),
      urgency: pick<number>("urgency", d?.urgency),
    };
  }, [preview, answers, categories, departments, complaintText]);
  const tooLong = (details.description?.length ?? 0) > DESCRIPTION_MAX;

  const missing = ORDER.filter((k) => {
    if (k === "pincode" && skipped.has("pincode")) return false;
    if (k === "urgency") return answers.urgency === undefined; // the citizen always confirms urgency
    const v = details[k as keyof typeof details];
    return v === null || v === undefined || v === "";
  });
  const suggestedUrgency = preview?.draft.urgency ?? null;
  // Use the same server-side transcription for typed replies, edits and restored drafts.
  // An outdated response must never overwrite a later correction.
  const { title, locality, taluka } = details;
  const needsTranscription = [title, locality, taluka].some(value => value && /[^\x00-\x7f]/.test(value));
  const [transcriptionError, setTranscriptionError] = useState(false);
  useEffect(() => {
    setTranscriptionError(false);
    if (!needsTranscription || editing) return;
    let active = true;
    const fields = Object.fromEntries(Object.entries({ title, locality, taluka })
      .filter(([, value]) => value && /[^\x00-\x7f]/.test(value)));
    api.transcribeFields(fields).then(result => {
      if (!active) return;
      const converted = Object.fromEntries(Object.entries(result).filter(([, v]) => v != null));
      setAnswers(prev => ({ ...prev, ...converted }));
    }).catch(() => { if (active) setTranscriptionError(true); });
    return () => { active = false; };
  }, [needsTranscription, editing, title, locality, taluka]);

  const payload: ComplaintCreate | null =
    preview && !tooLong && !needsTranscription && missing.length === 0 && details.category_code && details.title && details.description && details.locality && details.taluka && details.urgency
      ? {
          title: details.title.slice(0, 100),
          description: details.description,
          ai_formatted_description:
            preview.draft.description &&
            !/^Reported issue:/i.test(preview.draft.description) &&
            preview.draft.description.trim() !== details.description.trim() &&
            /^[\x00-\x7F]*$/.test(preview.draft.description)
              ? preview.draft.description.trim()
              : null,
          category_code: details.category_code,
          location: { locality: details.locality, taluka: details.taluka, pincode: details.pincode || null },
          urgency: details.urgency,
        }
      : null;

  // Everything needed to resume this conversation later, plus the fields a draft checks.
  const snapshot = (): Record<string, unknown> => ({
    messages: messages.filter((m) => !m.rejected).map((m) => ({ from: m.from, text: m.text, lang: m.lang, ...(m.answer ? { answer: true } : {}) })),
    answers, skipped: [...skipped], asking, preview,
    title: details.title, description: details.description, category_code: details.category_code,
    locality: details.locality, taluka: details.taluka, pincode: details.pincode, urgency: details.urgency,
    report_id: preview?.report_id ?? null,
  });

  // Resume a saved draft (/report?draft=...).
  useEffect(() => {
    const id = params.get("draft");
    if (!id) return;
    api.draft(id).then((d) => {
      if (d.status !== "draft") { setNotice({ text: t("resume_missing"), tone: "error" }); return; }
      const p = d.payload as Record<string, unknown>;
      const saved = (p.messages as { from: Msg["from"]; text: string; lang?: Lang }[] | undefined) ?? [];
      const again = p.asking as FieldKey | null | undefined;
      // The question SARA was asking is asked again after the welcome, not twice.
      const kept = again && saved.length && saved[saved.length - 1].from === "sara" ? saved.slice(0, -1) : saved;
      const restored: Msg[] = kept.map((m) => ({ id: nextId.current++, from: m.from, text: m.text, at: new Date(), lang: m.lang ?? lang, ...((m as { answer?: boolean }).answer ? { answer: true } : {}) }));
      const savedLanguage = lang;
      restored.push({ id: nextId.current++, from: "sara", text: tIn("resume_welcome", savedLanguage), at: new Date(), lang: savedLanguage });
      if (again) restored.push({ id: nextId.current++, from: "sara", text: tIn(ASK[again], savedLanguage), at: new Date(), lang: savedLanguage });
      setMessages(restored.length > 1 ? restored : messages);
      setAnswers((p.answers as Answers) ?? {});
      setSkipped(new Set((p.skipped as FieldKey[]) ?? []));
      setPreview((p.preview as Preview | null) ?? null);
      setAsking(again ?? null);
      setDraftId(d.id);
      draftCreated.current = true;
      setSaveState("saved");
    }).catch(() => setNotice({ text: t("resume_missing"), tone: "error" }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Autosave a moment after each change, once the citizen has said something.
  useEffect(() => {
    if (created || queued || submitting || !messages.some((m) => m.from === "citizen")) return;
    if (created || queued || !messages.some((m) => m.from === "citizen" && !m.rejected)) return;
    const timer = window.setTimeout(async () => {
      const id = draftId ?? newId();
      if (!draftId) setDraftId(id);
      setSaveState("saving");
      try {
        if (!draftCreated.current) {
          await api.createDraft(id, snapshot());
          draftCreated.current = true;
        } else {
          await api.updateDraft(id, snapshot());
        }
        setSaveState("saved");
      } catch (e) {
        setSaveState(isOffline(e) ? "offline" : "idle");
      }
    }, 1200);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [messages, answers, skipped, preview, submitting]);

  // A report waiting for a connection was sent (from the banner or a retry here).
  useEffect(() => onPendingSent((id, complaint) => {
    if (queued && id === queued.draftId) { setQueued(null); setCreated(complaint); }
  }), [queued]);

  function askNext(nextMissing: FieldKey[], responseLang = chatLang) {
    const next = nextMissing[0] ?? null;
    setAsking(next);
    if (next) {
      say("sara", tIn(ASK[next], responseLang), false, responseLang);
    } else say("sara", tIn("chat_understood", responseLang), false, responseLang);
  }

  async function send(e?: FormEvent) {
    e?.preventDefault();
    const text = input.trim();
    if (!text || busy) return;
    setInput("");
    setError(null);
    setNotice(null);
    const responseLang = lang;
    const isAnswer = Boolean(preview && asking && asking !== "category_code");
    say("citizen", text, isAnswer);

    // An answer to SARA's question: pick out each detail it contains instead of
    // putting the whole reply into the one field that was asked.
    if (preview && asking && asking !== "category_code") {
      const placeMissing = missing.filter((k): k is PlaceField => k === "locality" || k === "taluka" || k === "pincode");
      const parsed = parseAnswer(text, asking as PlaceField | "urgency", placeMissing);
      const found = Object.fromEntries(Object.entries(parsed).filter(([, v]) => v !== undefined && v !== ""));
      if (!(asking in found)) {
        // Nothing usable for the question itself: keep what we did find and ask again.
        if (Object.keys(found).length) setAnswers({ ...answers, ...found });
        say("sara", tIn(asking === "pincode" ? "ask_pincode_again" : asking === "urgency" ? "ask_urgency" : ASK[asking], responseLang), false, responseLang);
        return;
      }
      const nextAnswers = { ...answers, ...found };
      setAnswers(nextAnswers);
      askNext(missing.filter((k) => !(k in found)), responseLang);
      return;
    }

    setBusy(true);
    try {
      const all = [citizenText, text].filter(Boolean).join("\n").slice(-6000);
      const result = await api.extract(all, text);
      setPreview(result);
      if (result.requires_review) say("sara", tIn("chat_review_note", responseLang), false, responseLang);
      // Work out what is still missing after this answer.
      const d = result.draft;
      const has = (k: FieldKey) =>
        answers[k] !== undefined && answers[k] !== null && answers[k] !== ""
          ? true
          : k === "category_code" ? Boolean(d.category_code)
          : k === "urgency" ? false // always confirmed by the citizen
          : k === "pincode" ? Boolean(d.location.pincode) || skipped.has("pincode")
          : Boolean(d.location[k as "locality" | "taluka"]);
      askNext(ORDER.filter((k) => !has(k)), responseLang);
    } catch (err) {
      // Not a civic complaint: SARA answers politely in the citizen's language and
      // the message is left out of the report.
      const code = err instanceof ApiError ? ((err.body as { detail?: { code?: string } } | null)?.detail?.code ?? "") : "";
      if (err instanceof ApiError && err.status === 422 && (REJECT_CODES as readonly string[]).includes(code)) {
        setMessages((all) => {
          const copy = [...all];
          for (let i = copy.length - 1; i >= 0; i--) if (copy[i].from === "citizen") { copy[i] = { ...copy[i], rejected: true }; break; }
          return copy;
        });
        say("sara", tIn(`reject_${code.toLowerCase()}` as TKey, responseLang), false, responseLang);
      } else {
        setError((err as Error).message);
      }
    } finally {
      setBusy(false);
    }
  }

  function chooseOption(key: "category_code" | "urgency", value: string | number, label: string) {
    say("citizen", label, true);
    const nextAnswers = { ...answers, [key]: value };
    setAnswers(nextAnswers);
    askNext(ORDER.filter((k) => k !== key && missing.includes(k)));
  }

  function skipPincode() {
    const next = new Set(skipped).add("pincode");
    setSkipped(next);
    askNext(ORDER.filter((k) => k !== "pincode" && missing.includes(k)));
  }

  async function submit() {
    if (!preview || !payload) return;
    setSubmitError(null);
    setSubmitting(true);
    setError(null);
    // Written to this device first, then sent with a fixed Idempotency-Key: if the
    // connection drops, the same request is retried later and makes one complaint.
    const item: PendingSubmission = {
      draftId: draftId ?? newId(), key: newId(), title: payload.title, queuedAt: new Date().toISOString(), attempts: 0,
      payload: { ...snapshot(), ...payload, report_id: preview.report_id },
    };
    addPending(username, item);
    try {
      setCreated(await sendPending(username, item));
      if (params.get("draft")) setParams({}, { replace: true });
    } catch (err) {
      if (isOffline(err)) {
        setQueued(item);
      } else {
        removePending(username, item.draftId);
        setSubmitError((err as Error).message);
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function retryQueued() {
    if (!queued) return;
    setRetrying(true);
    try {
      const complaint = await sendPending(username, queued);
      setQueued(null);
      setCreated(complaint);
    } catch (err) {
      if (!isOffline(err)) setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setRetrying(false);
    }
  }

  function reset() {
    setMessages([{ id: nextId.current++, from: "sara", text: t("chat_greeting"), at: new Date(), lang }]);
    setPreview(null);
    setAnswers({});
    setSkipped(new Set());
    setAsking(null);
    setCreated(null);
    setSubmitError(null);
    setEditing(false);
    setError(null);
    setNotice(null);
    setDraftId(null);
    draftCreated.current = false;
    setSaveState("idle");
    setQueued(null);
    if (params.get("draft")) setParams({}, { replace: true });
  }

  if (queued) return <Waiting item={queued} busy={retrying} onRetry={retryQueued} error={error} />;
  if (created) return <Success complaint={created} categoryName={details.category?.name ?? created.category_code ?? ""} onAnother={reset} />;

  const urgencyLabels: TKey[] = ["urgency_1", "urgency_2", "urgency_3", "urgency_4", "urgency_5"];

  return (
    <div className="mx-auto max-w-6xl px-4 py-8">
      <div className="mb-5 flex items-center justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold text-navy">{t("chat_title")}</h1>
          {saveState !== "idle" && (
            <p role="status" className={`mt-1 text-sm ${saveState === "offline" ? "text-warning" : "text-muted"}`}>
              {saveState === "saving" ? t("draft_saving") : saveState === "saved" ? t("draft_saved") : t("draft_offline")}
            </p>
          )}
        </div>
        {messages.length > 1 && (
          <Button variant="ghost" size="sm" onClick={reset}><RotateCcw className="size-4" aria-hidden /> {t("chat_clear")}</Button>
        )}
      </div>

      <div className="grid gap-6 lg:grid-cols-[1.2fr_1fr]">
        {/* Conversation */}
        <section aria-label="Conversation" className="flex min-h-[32rem] flex-col rounded-[var(--radius-panel)] border border-line bg-white">
          <ol className="flex-1 space-y-4 overflow-y-auto p-4 sm:p-5" aria-live="polite">
            {messages.map((m) => (
              <li key={m.id} className={`flex ${m.from === "citizen" ? "justify-end" : "justify-start"}`}>
                <div className="max-w-[85%]">
                  <div className={`rounded-2xl px-4 py-2.5 text-[1.05rem] ${m.from === "citizen" ? "rounded-br-sm bg-primary text-white" : "rounded-bl-sm bg-sky text-ink"}`}>
                    {m.text}
                  </div>
                  <div className={`mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-muted ${m.from === "citizen" ? "justify-end" : ""}`}>
                    <span className="whitespace-nowrap">{m.from === "sara" ? "SARA, " : ""}{m.at.toLocaleTimeString(lang + "-IN", { hour: "2-digit", minute: "2-digit" })}</span>
                    {m.from === "sara" && <ListenButton text={m.text} lang={m.lang} />}
                  </div>
                </div>
              </li>
            ))}
            {payload && !editing && !busy && (
              <li className="flex">
                <a href="#understood" className="rounded-full bg-navy px-4 py-2 font-semibold text-white hover:bg-navy-soft lg:hidden">{t("review_title").replace(/\.$/, "")}</a>
              </li>
            )}
            {busy && (
              <li className="flex" role="status" aria-label={t("chat_thinking")}>
                <div className="flex gap-1 rounded-2xl rounded-bl-sm bg-sky px-4 py-3.5">
                  {[0, 1, 2].map((i) => <span key={i} className="anim-dot size-2 rounded-full bg-primary" style={{ animationDelay: `${i * 0.18}s` }} />)}
                </div>
              </li>
            )}
            <li aria-hidden="true" ref={listEnd} />
          </ol>

          {/* Quick answers for the current question */}
          {!busy && asking === "category_code" && (
            <div className="border-t border-line px-4 py-3">
              <label htmlFor="cat-pick" className="sr-only">{t("choose_category")}</label>
              <select id="cat-pick" className={inputClass} defaultValue="" onChange={(e) => {
                const c = categories.find((x) => x.code === e.target.value);
                if (c) chooseOption("category_code", c.code, c.name);
              }}>
                <option value="" disabled>{t("choose_category")}</option>
                {pickable.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}
              </select>
            </div>
          )}
          {!busy && asking === "urgency" && (
            <div className="flex flex-wrap gap-2 border-t border-line px-4 py-3" role="group" aria-label={t("ask_urgency")}>
              {suggestedUrgency && (
                <p className="w-full text-sm text-muted">
                  {t("urgency_suggested")}: <span className="font-semibold text-ink">{suggestedUrgency}. {t(urgencyLabels[suggestedUrgency - 1])}</span>
                  {preview?.urgency_reasons?.length ? ` (${preview.urgency_reasons.join("; ")})` : ""}
                </p>
              )}
              {urgencyLabels.map((k, i) => (
                <button key={k} className={`rounded-full border px-3 py-1.5 font-medium hover:border-primary hover:bg-sky ${suggestedUrgency === i + 1 ? "border-primary bg-sky ring-2 ring-primary/30" : "border-line"}`}
                  onClick={() => chooseOption("urgency", i + 1, `${i + 1}. ${t(k)}`)}>
                  {i + 1}. {t(k)}
                </button>
              ))}
            </div>
          )}
          {!busy && asking === "pincode" && (
            <div className="border-t border-line px-4 py-2 text-right">
              <button className="text-sm font-medium text-primary hover:underline" onClick={skipPincode}>{t("skip_pin")}</button>
            </div>
          )}
          {messages.length <= 1 && (
            <div className="flex flex-wrap gap-2 border-t border-line px-4 py-3">
              {(["chat_suggest_1", "chat_suggest_2", "chat_suggest_3", "chat_suggest_4"] as TKey[]).map((k) => (
                <button key={k} onClick={() => setInput(t(k))} className="rounded-full bg-page px-3 py-1.5 text-sm text-ink hover:bg-sky">{t(k)}</button>
              ))}
            </div>
          )}

          {notice && (
            <p className={`border-t border-line px-4 py-2 text-sm ${notice.tone === "error" ? "text-critical-dark" : "text-muted"}`} role="status">{notice.text}</p>
          )}
          {error && <div className="px-4 pb-2"><ErrorNote message={error} /></div>}

          <form onSubmit={send} className="flex items-end gap-2 border-t border-line p-3">
            <VoiceRecorder disabled={busy} onText={(text) => setInput((v) => (v ? `${v} ${text}` : text))}
              onNotice={(text, tone = "info") => setNotice(text ? { text, tone } : null)} />
            <label htmlFor="chat-input" className="sr-only">{t("chat_placeholder")}</label>
            <textarea id="chat-input" rows={2} value={input} maxLength={1500} placeholder={t("chat_placeholder")}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(); } }}
              className={`${inputClass} min-h-12 resize-none text-[1.05rem]`} />
            <Button type="submit" busy={busy} disabled={!input.trim()} className="h-12 shrink-0" aria-label={t("chat_send")}>
              <Send className="size-4" aria-hidden /><span className="hidden sm:inline">{t("chat_send")}</span>
            </Button>
          </form>
        </section>

        {/* What SARA understood */}
        <section id="understood" aria-label={t("understood_title")} className="scroll-mt-4 h-fit rounded-[var(--radius-panel)] border border-line bg-white lg:sticky lg:top-6">
          <header className="flex items-center justify-between border-b border-line px-5 py-3">
            <h2 className="flex items-center gap-2 text-lg font-semibold text-navy"><Sparkles className="size-4.5 text-saffron" aria-hidden />{t("understood_title")}</h2>
            {preview && !editing && <Button variant="ghost" size="sm" onClick={() => setEditing(true)}><Pencil className="size-4" aria-hidden />{t("edit_details")}</Button>}
          </header>
          {!preview ? (
            <p className="px-5 py-8 text-muted">{t("understood_empty")}</p>
          ) : editing ? (
            <EditForm details={details} categories={pickable} onCancel={() => setEditing(false)}
              onSave={(a) => { setSubmitError(null); setAnswers({ ...answers, ...a }); setEditing(false); setAsking(null); }} />
          ) : (
            <div className="px-5 py-4">
              <dl className="divide-y divide-line">
                <Row label={t("f_category")} value={details.category?.name} empty={t("not_yet")} />
                <Row label={t("f_department")} value={details.department} empty={t("not_yet")} />
                <Row label={t("f_title")} value={details.title} empty={t("not_yet")} />
                <Row label={t("f_description")} value={details.description} empty={t("not_yet")} />
                <Row label={t("f_locality")} value={details.locality} empty={t("not_yet")} />
                <Row label={t("f_taluka")} value={details.taluka} empty={t("not_yet")} />
                <Row label={t("f_pincode")} value={details.pincode} empty={skipped.has("pincode") ? "—" : t("not_yet")} />
                <Row label={t("f_urgency")} value={details.urgency ? `${details.urgency} of 5, ${t(urgencyLabels[details.urgency - 1])}` : null} empty={t("not_yet")} />
              </dl>
              {preview.requires_review && (
                <p className="mt-4 flex gap-2 rounded-md bg-warning-soft px-3 py-2 text-sm text-warning"><ShieldCheck className="mt-0.5 size-4 shrink-0" aria-hidden />{t("chat_review_note")}</p>
              )}
              {payload ? (
                <div className="mt-5 border-t border-line pt-4">
                  <p className="font-semibold">{t("review_title")}</p>
                  {submitError && <div className="mt-3"><ErrorNote message={submitError} /></div>}
                  <div className="mt-3 flex flex-wrap gap-2">
                    <Button variant="secondary" onClick={() => setEditing(true)}><Pencil className="size-4" aria-hidden />{t("edit_details")}</Button>
                    <Button onClick={submit} busy={submitting}><Check className="size-4" aria-hidden />{submitting ? t("submitting") : t("confirm_submit")}</Button>
                  </div>
                </div>
              ) : tooLong ? (
                <div className="mt-4 flex flex-wrap items-center gap-3 rounded-md bg-warning-soft px-3 py-2 text-sm text-warning">
                  <span>{t("too_long").replace("{n}", String(details.description?.length ?? 0)).replace("{max}", String(DESCRIPTION_MAX))}</span>
                  <Button variant="secondary" onClick={() => setEditing(true)}><Pencil className="size-4" aria-hidden />{t("edit_details")}</Button>
                </div>
              ) : (
                missing.length > 0 && <p className="mt-4 text-sm text-muted">{t("chat_need")} {missing.map((k) => t(`f_${k === "category_code" ? "category" : k}` as TKey)).join(", ")}</p>
              )}
            </div>
          )}
          {transcriptionError && <p role="alert">{t("error_generic")} {t("edit_details")}</p>}
        </section>
      </div>
    </div>
  );
}

function Row({ label, value, empty }: { label: string; value: string | number | null | undefined; empty: string }) {
  return (
    <div className="grid grid-cols-[8.5rem_1fr] gap-3 py-2">
      <dt className="text-muted">{label}</dt>
      <dd key={String(value)} className={value ? "anim-fill rounded font-medium" : "text-muted/70 italic"}>{value || empty}</dd>
    </div>
  );
}

type Details = {
  category_code: string | null; title: string | null; description: string | null;
  locality: string | null; taluka: string | null; pincode: string | null; urgency: number | null;
};

function EditForm({ details, categories, onSave, onCancel }: {
  details: Details; categories: Category[]; onSave: (a: Answers) => void; onCancel: () => void;
}) {
  const { t } = useI18n();
  const [v, setV] = useState({
    category_code: details.category_code ?? "", title: details.title ?? "", description: details.description ?? "",
    locality: details.locality ?? "", taluka: details.taluka ?? "", pincode: details.pincode ?? "", urgency: details.urgency ?? 3,
  });
  const set = (k: keyof typeof v) => (e: { target: { value: string } }) => setV({ ...v, [k]: k === "urgency" ? Number(e.target.value) : e.target.value });
  return (
    <form className="space-y-4 px-5 py-4" onSubmit={(e) => { e.preventDefault(); onSave({ ...v, pincode: v.pincode || null }); }}>
      <Field label={t("f_category")} htmlFor="e-cat">
        <select id="e-cat" required className={inputClass} value={v.category_code} onChange={set("category_code")}>
          <option value="" disabled>{t("choose_category")}</option>
          {categories.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}
          {details.category_code && !categories.some((c) => c.code === details.category_code) && <option value={details.category_code}>{details.category_code}</option>}
        </select>
      </Field>
      <Field label={t("f_title")} htmlFor="e-title"><input id="e-title" required minLength={5} maxLength={100} className={inputClass} value={v.title} onChange={set("title")} /></Field>
      <Field label={t("f_description")} htmlFor="e-desc"><textarea id="e-desc" required minLength={1} maxLength={DESCRIPTION_MAX} rows={4} className={inputClass} value={v.description} onChange={set("description")} /></Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("f_locality")} htmlFor="e-loc"><input id="e-loc" required minLength={2} maxLength={100} className={inputClass} value={v.locality} onChange={set("locality")} /></Field>
        <Field label={t("f_taluka")} htmlFor="e-tal"><input id="e-tal" required minLength={2} maxLength={100} className={inputClass} value={v.taluka} onChange={set("taluka")} /></Field>
        <Field label={t("f_pincode")} htmlFor="e-pin"><input id="e-pin" inputMode="numeric" pattern="[1-9][0-9]{5}" className={inputClass} value={v.pincode} onChange={e => setV({ ...v, pincode: e.target.value.replace(/[०-९]/g, c => String(c.charCodeAt(0) - 0x966)).replace(/\s/g, "") })} /></Field>
        <Field label={t("f_urgency")} htmlFor="e-urg">
          <select id="e-urg" className={inputClass} value={v.urgency} onChange={set("urgency")}>
            {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}. {t(`urgency_${n}` as TKey)}</option>)}
          </select>
        </Field>
      </div>
      <div className="flex gap-2">
        <Button type="submit">{t("save_details")}</Button>
        <Button type="button" variant="ghost" onClick={onCancel}>{t("cancel")}</Button>
      </div>
    </form>
  );
}

function Success({ complaint, categoryName, onAnother }: { complaint: Complaint; categoryName: string; onAnother: () => void }) {
  const { t, lang, status } = useI18n();
  const [copied, setCopied] = useState(false);
  const trackingId = complaint.registration_number || `#${complaint.id}`;
  const copyValue = complaint.registration_number || String(complaint.id);
  return (
    <div className="mx-auto max-w-xl px-4 py-14">
      <div className="rounded-[var(--radius-panel)] border border-line bg-white p-7">
        <span className="flex size-12 items-center justify-center rounded-full bg-success-soft text-success"><Check className="size-6" aria-hidden /></span>
        <h1 className="mt-4 text-2xl font-bold text-navy" tabIndex={-1} ref={(el) => el?.focus()}>{t("success_title")}</h1>
        <dl className="mt-6 grid grid-cols-[auto_1fr] gap-x-6 gap-y-3">
          <dt className="text-muted">{complaint.registration_number ? t("status_reg_number") : t("success_id")}</dt>
          <dd className="flex flex-wrap items-center gap-3">
            <span className="font-mono text-2xl font-bold tracking-wide text-navy">{trackingId}</span>
            <button className="inline-flex items-center gap-1 whitespace-nowrap text-sm font-semibold text-primary hover:underline"
              onClick={() => { void navigator.clipboard?.writeText(copyValue); setCopied(true); }}>
              {copied ? <Check className="size-4" aria-hidden /> : <Copy className="size-4" aria-hidden />}{copied ? t("copied") : t("copy_id")}
            </button>
          </dd>
          <dt className="text-muted">{t("success_date")}</dt><dd>{fmtDate(complaint.created_at, lang)}</dd>
          <dt className="text-muted">{t("f_category")}</dt><dd>{categoryName}</dd>
          <dt className="text-muted">{t("f_department")}</dt><dd>{complaint.department}</dd>
          <dt className="text-muted">{t("f_status")}</dt><dd><StatusBadge status={complaint.status} label={status(complaint.status)} /></dd>
        </dl>
        <div className="mt-7 flex flex-wrap gap-3">
          <Link to={`/my/${complaint.id}`} className="inline-flex h-11 items-center rounded-lg bg-primary px-5 font-semibold text-white hover:bg-primary-dark">{t("track")}</Link>
          {complaint.registration_number && (
            <Link to={`/status?reg=${encodeURIComponent(complaint.registration_number)}`} className="inline-flex h-11 items-center rounded-lg border border-line bg-white px-4 font-semibold text-primary hover:border-primary hover:bg-sky">
              {t("status_view_public")}
            </Link>
          )}
          <Button variant="secondary" onClick={onAnother}>{t("report_another")}</Button>
        </div>
      </div>
    </div>
  );
}

function Waiting({ item, busy, onRetry, error }: { item: PendingSubmission; busy: boolean; onRetry: () => void; error: string | null }) {
  const { t } = useI18n();
  return (
    <div className="mx-auto max-w-xl px-4 py-14">
      <div className="rounded-[var(--radius-panel)] border border-line bg-white p-7" role="status">
        <span className="flex size-12 items-center justify-center rounded-full bg-warning-soft text-warning"><CloudOff className="size-6" aria-hidden /></span>
        <h1 className="mt-4 text-2xl font-bold text-navy" tabIndex={-1} ref={(el) => el?.focus()}>{t("pending_title")}</h1>
        <p className="mt-3">{t("pending_body")}</p>
        <p className="mt-3 rounded-md bg-page px-3 py-2 font-medium">{item.title}</p>
        {error && <div className="mt-3"><ErrorNote message={error} /></div>}
        <div className="mt-6"><Button onClick={onRetry} busy={busy}>{t("pending_try")}</Button></div>
      </div>
    </div>
  );
}
