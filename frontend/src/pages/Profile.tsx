import { LanguagePicker } from "../components/CitizenLayout";
import { useAuth } from "../lib/auth";
import { useI18n } from "../lib/i18n";

export function Profile() {
  const { user } = useAuth();
  const { t } = useI18n();
  return (
    <section className="mx-auto max-w-lg space-y-5 rounded-xl border border-line bg-white p-6">
      <h1 className="text-3xl font-bold text-navy">{t("profile")}</h1>
      <p>{t("username")} · {user?.username}</p>
      <h2 className="text-lg font-semibold">{t("preferred_language")}</h2>
      <LanguagePicker />
      <p className="text-sm text-muted" role="status">{t("auto_save")}</p>
    </section>
  );
}
