import { Link } from "react-router-dom";
import { useI18n } from "../../lib/i18n";

/** Plain-language help. Kept short; the same rules the backend enforces. */
export function Help() {
  const { t } = useI18n();
  const items: [string, string][] = [
    ["How do I report a problem?", "Sign in, open Report a problem and describe it in your own words, typed or spoken. SARA shows you what it understood. Nothing is sent until you press Confirm and submit."],
    ["Which languages can I use?", "English, हिंदी and मराठी, or a mix. Use the language menu at the top to change the interface language."],
    ["Who sees my complaint?", "You, and staff of the department responsible. Reports about harassment, safety or other sensitive matters are shown only to specially cleared officers and are never handled automatically."],
    ["Why does SARA ask me questions?", "A department needs the place, the taluka, the PIN code and how urgent it is. SARA asks only for what is missing."],
    ["What if the department says it is fixed but it is not?", "Open the complaint in My complaints and choose No, the problem is still there. The complaint is reopened and sent back to the department."],
    ["Does AI decide my complaint?", "No. AI suggests the category and helps officers find similar past cases. People make the decisions, and only you can close your complaint."],
  ];
  return (
    <div className="mx-auto max-w-3xl px-4 py-12">
      <h1 className="text-3xl font-bold text-navy">{t("nav_help")}</h1>
      <dl className="mt-8 divide-y divide-line rounded-[var(--radius-panel)] border border-line bg-white">
        {items.map(([q, a]) => (
          <div key={q} className="px-5 py-4">
            <dt className="text-lg font-semibold">{q}</dt>
            <dd className="mt-1 text-muted">{a}</dd>
          </div>
        ))}
      </dl>
      <Link to="/report" className="mt-8 inline-flex h-12 items-center rounded-lg bg-primary px-5 font-semibold text-white hover:bg-primary-dark">{t("nav_report")}</Link>
    </div>
  );
}
