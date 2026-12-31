import { useEffect, useRef, useState, type FormEvent } from "react";
import { Camera, UserRound } from "lucide-react";
import { LanguagePicker } from "../components/CitizenLayout";
import { ContactInputs } from "../components/ContactInputs";
import { Button, ErrorNote, Field, inputClass } from "../components/ui";
import { api, ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useI18n, type TKey } from "../lib/i18n";
import type { ContactFields } from "../lib/types";

function Picture() {
  const { t } = useI18n();
  const [photo, setPhoto] = useState<string | null>(null);
  const [busy, setBusy] = useState(true);
  const [failure, setFailure] = useState<TKey | null>(null);
  const [saved, setSaved] = useState(false);
  const file = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let active = true;
    api.photo().then(data => { if (active) setPhoto(data.photo); })
      .catch(() => { if (active) setFailure("photo_error"); })
      .finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, []);

  async function update(next: File | null) {
    setSaved(false);
    setFailure(null);
    if (next && next.size > 3 * 1024 * 1024) return setFailure("photo_too_large");
    setBusy(true);
    try {
      setPhoto((await api.setPhoto(next)).photo);
      setSaved(true);
    } catch (err) {
      setFailure(err instanceof ApiError && err.status === 413 ? "photo_too_large"
        : err instanceof ApiError && err.status === 422 ? "photo_invalid" : "photo_error");
    }
    finally { setBusy(false); }
  }

  return <section className="space-y-3">
    <h2 className="text-lg font-semibold">{t("photo")}</h2>
    <div className="flex flex-wrap items-center gap-4">
      {photo ? <img className="size-24 rounded-full object-cover" src={photo} alt={t("photo")} />
        : <div className="grid size-24 place-items-center rounded-full bg-sky text-primary"><UserRound size={40} aria-hidden /></div>}
      <input hidden type="file" ref={file} accept="image/jpeg,image/png,image/webp" onChange={e => {
        const next = e.target.files?.[0];
        e.target.value = "";
        if (next) void update(next);
      }} />
      <Button variant="secondary" disabled={busy} onClick={() => file.current?.click()}>
        <Camera className="size-4" aria-hidden />{t("change_photo")}
      </Button>
      {photo && <Button variant="ghost" disabled={busy} onClick={() => update(null)}>{t("remove_photo")}</Button>}
    </div>
    <p className="text-sm text-muted">{t("photo_hint")}</p>
    {failure && <ErrorNote message={t(failure)} />}
    <p role="status">{saved && t("photo_saved")}</p>
  </section>;
}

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
      <Picture />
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
