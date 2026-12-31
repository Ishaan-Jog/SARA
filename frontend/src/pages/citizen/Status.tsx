import { useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { ArrowRight, Check, Copy, Search } from "lucide-react";
import { ReCaptcha } from "../../components/ReCaptcha";
import { Button, ErrorNote, StatusBadge, inputClass } from "../../components/ui";
import { useAccessibility } from "../../lib/accessibility";
import { api } from "../../lib/api";
import { fmtDateTime, normalizeRegistrationNumber } from "../../lib/format";
import { useI18n } from "../../lib/i18n";
import type { PublicStatusResult } from "../../lib/types";

export function PublicStatus() {
  const { t, status: statusLabel } = useI18n();
  const { theme, settings } = useAccessibility();
  const [params] = useSearchParams();
  const initialReg = normalizeRegistrationNumber(params.get("reg"));

  const [registrationNumber, setRegistrationNumber] = useState(initialReg);
  const [recaptchaToken, setRecaptchaToken] = useState<string | null>(null);
  const [resetSignal, setResetSignal] = useState(0);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<PublicStatusResult | null>(null);
  const [copied, setCopied] = useState(false);

  const recaptchaTheme: "light" | "dark" =
    settings.highContrast ? "light" : settings.darkContrast || theme === "dark" ? "dark" : "light";

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const reg = normalizeRegistrationNumber(registrationNumber);
    if (!reg) return;
    if (!recaptchaToken) {
      setError(t("status_recaptcha_required"));
      return;
    }

    setSubmitting(true);
    setError(null);
    try {
      const data = await api.publicStatus(reg, recaptchaToken);
      setResult(data);
      setCopied(false);
    } catch (err) {
      setError((err as Error).message);
      setRecaptchaToken(null);
      setResetSignal((n) => n + 1);
    } finally {
      setSubmitting(false);
    }
  }

  function handleTrackAnother() {
    setResult(null);
    setError(null);
    setRecaptchaToken(null);
    setResetSignal((n) => n + 1);
    setCopied(false);
  }

  async function copyRegistrationNumber(value: string) {
    try {
      await navigator.clipboard?.writeText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      // Clipboard API may be unavailable in restricted contexts
    }
  }

  return (
    <div className="mx-auto max-w-2xl px-4 py-10 sm:py-12">
      <div className="mb-6">
        <h1 className="text-3xl font-bold text-navy">{t("status_title")}</h1>
        <p className="mt-1.5 text-muted">{t("status_subtitle")}</p>
      </div>

      {!result ? (
        <form
          onSubmit={handleSubmit}
          className="space-y-5 rounded-[var(--radius-panel)] border border-line bg-white p-6 sm:p-7"
        >
          <p className="text-sm font-medium text-critical-dark dark:text-critical">
            {t("status_mandatory_note")}
          </p>

          <div className="space-y-1.5">
            <label htmlFor="reg-number" className="block font-medium text-ink">
              {t("status_reg_label")}{" "}
              <span className="text-critical-dark dark:text-critical" aria-hidden>*</span>
            </label>
            <input
              id="reg-number"
              type="text"
              required
              autoComplete="off"
              spellCheck={false}
              maxLength={40}
              placeholder={t("status_reg_placeholder")}
              value={registrationNumber}
              onChange={(e) => setRegistrationNumber(e.target.value.toUpperCase())}
              className={`${inputClass} font-mono tracking-wide`}
            />
          </div>

          <div className="space-y-1.5">
            <span className="block font-medium text-ink">
              {t("status_captcha_label")}{" "}
              <span className="text-critical-dark dark:text-critical" aria-hidden>*</span>
            </span>
            <ReCaptcha
              theme={recaptchaTheme}
              resetSignal={resetSignal}
              onToken={(token) => {
                setRecaptchaToken(token);
                if (token && error === t("status_recaptcha_required")) {
                  setError(null);
                }
              }}
              onLoadError={() => setError(t("status_recaptcha_error"))}
              loadingLabel={t("status_captcha_loading")}
            />
          </div>

          {error && <ErrorNote message={error} />}

          <div className="pt-1">
            <Button
              type="submit"
              size="lg"
              busy={submitting}
              disabled={!recaptchaToken || submitting}
              className="w-full sm:w-auto"
            >
              {t("status_proceed")}
              {!submitting && <ArrowRight className="size-4.5" aria-hidden />}
            </Button>
          </div>
        </form>
      ) : (
        <section
          aria-live="polite"
          className="rounded-[var(--radius-panel)] border border-line bg-white p-6 sm:p-7"
        >
          <div className="flex flex-wrap items-start justify-between gap-4 border-b border-line pb-5">
            <div>
              <p className="text-sm text-muted">{t("status_reg_number")}</p>
              <div className="mt-1 flex flex-wrap items-center gap-2.5">
                <span className="font-mono text-2xl font-bold tracking-wide text-navy">
                  {result.registration_number}
                </span>
                <button
                  type="button"
                  onClick={() => void copyRegistrationNumber(result.registration_number)}
                  className="inline-flex items-center gap-1 rounded-md border border-line bg-page px-2.5 py-1 text-sm font-medium text-primary hover:border-primary hover:bg-sky"
                >
                  {copied ? (
                    <Check className="size-3.5" aria-hidden />
                  ) : (
                    <Copy className="size-3.5" aria-hidden />
                  )}
                  {copied ? t("copied") : t("copy_id")}
                </button>
              </div>
            </div>
            <StatusBadge status={result.status} label={statusLabel(result.status)} />
          </div>

          <dl className="mt-5 grid gap-4 sm:grid-cols-2">
            <div>
              <dt className="text-sm text-muted">{t("status_category")}</dt>
              <dd className="mt-0.5 font-medium text-ink">{result.category ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-sm text-muted">{t("status_department")}</dt>
              <dd className="mt-0.5 font-medium text-ink">{result.department ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-sm text-muted">{t("status_created")}</dt>
              <dd className="mt-0.5 font-medium text-ink">{fmtDateTime(result.created_at)}</dd>
            </div>
            <div>
              <dt className="text-sm text-muted">{t("status_updated")}</dt>
              <dd className="mt-0.5 font-medium text-ink">{fmtDateTime(result.updated_at)}</dd>
            </div>
          </dl>

          <div className="mt-7 border-t border-line pt-5">
            <h2 className="text-lg font-semibold text-navy">{t("status_timeline")}</h2>
            <ol className="mt-4 space-y-4">
              {result.timeline.map((entry, idx) => {
                const isLast = idx === result.timeline.length - 1;
                return (
                  <li key={`${entry.timestamp}-${idx}`} className="relative flex gap-3.5">
                    <div className="flex flex-col items-center" aria-hidden>
                      <span
                        className={`mt-1.5 size-3 shrink-0 rounded-full border-2 ${
                          isLast
                            ? "border-primary bg-primary"
                            : "border-primary/60 bg-white"
                        }`}
                      />
                      {!isLast && <span className="mt-1 h-full w-0.5 bg-line" />}
                    </div>
                    <div className="pb-1">
                      <p className="font-semibold text-ink">{entry.status}</p>
                      {entry.remark && (
                        <p className="text-sm text-muted">{entry.remark}</p>
                      )}
                      <time
                        dateTime={entry.timestamp}
                        className="mt-0.5 block text-xs text-muted"
                      >
                        {fmtDateTime(entry.timestamp)}
                      </time>
                    </div>
                  </li>
                );
              })}
            </ol>
          </div>

          <div className="mt-7 flex flex-wrap gap-3 border-t border-line pt-5">
            <Button variant="secondary" onClick={handleTrackAnother}>
              <Search className="size-4" aria-hidden />
              {t("status_track_another")}
            </Button>
          </div>
        </section>
      )}
    </div>
  );
}
