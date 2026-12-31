import { useState, type FormEvent } from "react";
import { LanguagePicker } from "../components/CitizenLayout";
import { ContactInputs } from "../components/ContactInputs";
import { Button, ErrorNote, Field, inputClass } from "../components/ui";
import { ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useI18n } from "../lib/i18n";
import type { ContactFields } from "../lib/types";

export function Profile() {
  const { user, updateProfile } = useAuth();
  const { t } = useI18n();
  const [username, setUsername] = useState(user?.username ?? "");
  const [contact, setContact] = useState<ContactFields>({
    name: user?.name ?? "", phone: user?.phone ?? "", email: user?.email ?? null,
  });
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await updateProfile({username, ...contact});
      setSaved(true);
    } catch (err) {
      setError(err instanceof ApiError && err.status === 409 ? t("username_taken")
        : err instanceof ApiError && err.status === 422 ? t("profile_invalid") : t("error_generic"));
    } finally { setBusy(false); }
  }

  return (
    <section className="mx-auto max-w-xl space-y-5 rounded-xl border border-line bg-white p-6">
      <h1 className="text-3xl font-bold text-navy">{t("profile")}</h1>
      <form className="space-y-4 border-y border-line py-5" onSubmit={save}
        onChange={() => { setSaved(false); setError(null); }}>
        <fieldset disabled={busy} className="space-y-4">
          <Field label={t("username")} htmlFor="username" hint={t("username_hint")}>
            <input id="username" className={inputClass} autoComplete="username" required minLength={3} maxLength={100}
              pattern="[a-z0-9_.\-]+" value={username} onChange={e => setUsername(e.target.value.toLowerCase())} />
          </Field>
          <ContactInputs value={contact} onChange={setContact} />
        </fieldset>
        {error && <ErrorNote message={error} />}
        <div className="flex flex-wrap items-center gap-3">
          <Button type="submit" busy={busy}>{t("save_profile")}</Button>
          <span role="status">{saved && t("profile_saved")}</span>
        </div>
      </form>
      <h2 className="text-lg font-semibold">{t("preferred_language")}</h2>
      <LanguagePicker />
      <p className="text-sm text-muted">{t("auto_save")}</p>
    </section>
  );
}
