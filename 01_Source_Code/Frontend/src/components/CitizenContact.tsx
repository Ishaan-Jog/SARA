import { useAuth } from "../lib/auth";
import { useI18n } from "../lib/i18n";
import type { Complaint } from "../lib/types";

export function CitizenContact({ complaint }: { complaint: Complaint }) {
  const { user } = useAuth();
  const { lang, t } = useI18n();
  const person = complaint.citizen;
  if (user?.role !== "admin" || !person) return null;
  const label = {en: "Citizen ID", hi: "नागरिक आईडी", mr: "नागरिक आयडी"}[lang];
  return <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 break-words text-sm text-ink">
    <span>{label} <strong>#{person.id}</strong></span>
    <span>{t("full_name")} · <bdi>{person.name || "—"}</bdi></span>
    <span>{t("phone")} · <bdi>{person.phone || "—"}</bdi></span>
  </div>;
}
