import { useI18n } from "../lib/i18n";
import type { ContactFields } from "../lib/types";
import { Field, inputClass } from "./ui";

export function ContactInputs({ value, onChange }: {
  value: ContactFields;
  onChange: (data: ContactFields) => void;
}) {
  const { t } = useI18n();
  return <>
    <Field label={t("full_name")} htmlFor="full-name">
      <input className={inputClass} id="full-name" autoComplete="name" required maxLength={120}
        value={value.name} onChange={e => onChange({...value, name: e.target.value})} />
    </Field>
    <Field label={t("phone")} htmlFor="phone" hint={t("phone_hint")}>
      <input className={inputClass} id="phone" type="tel" autoComplete="tel" required maxLength={32}
        value={value.phone} onChange={e => onChange({...value, phone: e.target.value})} />
    </Field>
    <Field label={t("email")} htmlFor="email">
      <input className={inputClass} id="email" type="email" autoComplete="email" maxLength={254}
        value={value.email ?? ""} onChange={e => onChange({...value, email: e.target.value || null})} />
    </Field>
  </>;
}
