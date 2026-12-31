import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Button, ErrorNote, Field, inputClass } from "../../components/ui";
import { ApiError } from "../../lib/api";
import type { ContactFields } from "../../lib/types";
import { ContactInputs } from "../../components/ContactInputs";
import { isStaff, useAuth } from "../../lib/auth";
import { useI18n, LANGS, type Lang } from "../../lib/i18n";

export function SignIn() {
  const { t } = useI18n();
  const { signIn, register } = useAuth();
  const navigate = useNavigate();
  const from = (useLocation().state as { from?: string } | null)?.from;
  const [mode, setMode] = useState<"signin" | "register">("signin");
  const [contact, setContact] = useState<ContactFields>({name: "", phone: "", email: null});
  const [username, setUsername] = useState("");
  const [language, setLanguage] = useState<Lang | "">("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (mode === "register" && !language) return;
    setBusy(true);
    setError(null);
    try {
      const user = mode === "signin" ? await signIn(username.trim(), password) : await register(username.trim(), password, language as Lang, contact);
      navigate(from ?? (isStaff(user) ? "/staff" : "/report"), { replace: true });
    } catch (err) {
      setError(mode === "register" && err instanceof ApiError && err.status === 409 ? t("username_taken")
        : mode === "register" && err instanceof ApiError && err.status === 422 ? t("profile_invalid")
        : (err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-md px-4 py-12">
      <h1 className="text-3xl font-bold text-navy">{mode === "signin" ? t("signin_title") : t("register_title")}</h1>
      <form onSubmit={submit} className="mt-8 space-y-5 rounded-[var(--radius-panel)] border border-line bg-white p-6">
        <Field label={t("username")} htmlFor="username" hint={mode === "register" ? t("username_hint") : undefined}>
          <input id="username" className={inputClass} autoComplete="username" required minLength={3} maxLength={100}
            pattern="[a-z0-9_.\-]+" value={username} onChange={(e) => setUsername(e.target.value.toLowerCase())} />
        </Field>
        {mode === "register" && (
          <>
          <ContactInputs value={contact} onChange={setContact} />
          <Field label={t("preferred_language")} htmlFor="preferred-language">
            <select id="preferred-language" className={inputClass} required value={language}
              onChange={e => setLanguage(e.target.value as Lang)}>
              <option value="" disabled>{t("choose_language")}</option>
              {LANGS.map(({code, label}) => <option key={code} value={code} lang={code}>{label}</option>)}
            </select>
          </Field>
          </>
        )}
        <Field label={t("password")} htmlFor="password" hint={mode === "register" ? t("password_hint") : undefined}>
          <input id="password" type="password" className={inputClass} required
            minLength={mode === "register" ? 12 : 1} maxLength={128}
            autoComplete={mode === "signin" ? "current-password" : "new-password"}
            value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        {error && <ErrorNote message={error} />}
        <Button type="submit" busy={busy} className="w-full" size="lg">{mode === "signin" ? t("signin_btn") : t("register_btn")}</Button>
      </form>
      <button className="mt-5 font-semibold text-primary hover:underline" onClick={() => { setMode(mode === "signin" ? "register" : "signin"); setError(null); }}>
        {mode === "signin" ? t("to_register") : t("to_signin")}
      </button>
      <div className="mt-6 border-t border-line pt-5 text-sm">
        <Link to="/status" className="font-semibold text-primary hover:underline">
          {t("status_signin_link")} →
        </Link>
      </div>
    </div>
  );
}
