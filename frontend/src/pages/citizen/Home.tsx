import { Link } from "react-router-dom";
import { Building2, CheckCircle2, Eye, Languages, MessageSquareText, ShieldCheck, Sparkles, UserCheck } from "lucide-react";
import { useAuth } from "../../lib/auth";
import { useI18n } from "../../lib/i18n";

export function Home() {
  const { user } = useAuth();
  const { t } = useI18n();
  const steps = [
    { icon: MessageSquareText, title: t("how_1_t"), body: t("how_1_b") },
    { icon: Sparkles, title: t("how_2_t"), body: t("how_2_b") },
    { icon: Building2, title: t("how_3_t"), body: t("how_3_b") },
    { icon: CheckCircle2, title: t("how_4_t"), body: t("how_4_b") },
  ];
  const trust = [
    { icon: Languages, text: t("trust_1") },
    { icon: Sparkles, text: t("trust_2") },
    { icon: Eye, text: t("trust_3") },
    { icon: ShieldCheck, text: t("trust_4") },
    { icon: UserCheck, text: t("trust_5") },
  ];

  return (
    <>
      <section className="bg-white">
        <div className="mx-auto grid max-w-6xl items-center gap-10 px-4 py-12 md:grid-cols-[1.05fr_1fr] md:py-20">
          <div>
            <h1 className="text-4xl font-bold text-navy sm:text-5xl">{t("hero_title")}</h1>
            <p className="mt-5 max-w-xl text-lg text-muted sm:text-xl">{t("hero_body")}</p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link to="/report" className="inline-flex h-13 items-center rounded-lg bg-primary px-6 text-lg font-semibold text-white hover:bg-primary-dark">{t("hero_cta")}</Link>
              <Link to={user ? "/my" : "/status"} className="inline-flex h-13 items-center rounded-lg border border-line px-6 text-lg font-semibold text-primary hover:border-primary hover:bg-sky">{t("hero_cta2")}</Link>
            </div>
          </div>
          <HeroExample />
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-14">
        <h2 className="text-2xl font-bold text-navy sm:text-3xl">{t("how_title")}</h2>
        <ol className="mt-8 grid gap-x-8 gap-y-8 sm:grid-cols-2 lg:grid-cols-4">
          {steps.map((s, i) => (
            <li key={s.title} className="relative border-l-2 border-sky pl-5">
              <span className="absolute -left-[0.85rem] top-0 flex size-6 items-center justify-center rounded-full bg-navy text-sm font-bold text-white">{i + 1}</span>
              <s.icon className="mb-2 size-6 text-teal" aria-hidden />
              <h3 className="text-lg font-semibold">{s.title}</h3>
              <p className="mt-1 text-muted">{s.body}</p>
            </li>
          ))}
        </ol>
      </section>

      <section className="border-y border-line bg-white">
        <div className="mx-auto grid max-w-6xl gap-8 px-4 py-14 md:grid-cols-[1fr_2fr]">
          <h2 className="text-2xl font-bold text-navy sm:text-3xl">{t("trust_title")}</h2>
          <ul className="grid gap-4 sm:grid-cols-2">
            {trust.map((x) => (
              <li key={x.text} className="flex gap-3">
                <x.icon className="mt-1 size-5 shrink-0 text-primary" aria-hidden />
                <span>{x.text}</span>
              </li>
            ))}
          </ul>
        </div>
      </section>
    </>
  );
}

/** A static example of what the assistant does. Clearly marked; not live data. */
function HeroExample() {
  const { t, lang } = useI18n();
  const example = {
    en: ["Bhokar, typed in Marathi", "Problem", "Where", "Goes to", "Example only. Your own report is shown to you before anything is sent."],
    hi: ["भोकर, मराठी में लिखा गया", "समस्या", "स्थान", "विभाग", "यह एक उदाहरण है। भेजने से पहले आप अपनी शिकायत जाँच सकते हैं।"],
    mr: ["भोकर, मराठीत लिहिलेले", "समस्या", "ठिकाण", "विभाग", "हे उदाहरण आहे. पाठवण्यापूर्वी तुम्हाला तुमची तक्रार तपासता येईल."],
  }[lang];
  return (
    <figure aria-label={example[0]} className="relative">
      <div className="rounded-2xl bg-navy p-5 text-white shadow-[0_24px_60px_-30px_rgba(23,43,77,0.55)] sm:p-6">
        <div className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-primary px-4 py-3 text-[1.05rem] leading-relaxed">
          बस स्थानकाजवळ पाण्याची पाईपलाईन फुटली आहे, दोन दिवसांपासून पाणी वाहून जात आहे.
        </div>
        <p className="mt-2 text-right text-sm text-white/60">{example[0]}</p>
        <div className="mt-5 rounded-xl bg-white p-4 text-ink">
          <p className="flex items-center gap-2 font-semibold text-navy"><Sparkles className="size-4 text-saffron" aria-hidden /> {t("understood_title")}</p>
          <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-[0.95rem]">
            <dt className="text-muted">{example[1]}</dt><dd className="font-medium">Water pipeline leakage</dd>
            <dt className="text-muted">{example[2]}</dt><dd className="font-medium">Near the bus stand, Bhokar</dd>
            <dt className="text-muted">{t("f_urgency")}</dt><dd className="font-medium">Serious (4 of 5)</dd>
            <dt className="text-muted">{example[3]}</dt><dd className="font-medium">Water Supply Department</dd>
          </dl>
        </div>
      </div>
      <figcaption className="mt-3 text-sm text-muted">{example[4]}</figcaption>
    </figure>
  );
}
