import { Link } from "react-router-dom";
import { useI18n } from "../../lib/i18n";

/** Plain-language help. Kept short; the same rules the backend enforces. */
export function Help() {
  const { t, lang } = useI18n();
  const items: [string, string][] = lang === "hi" ? [
    ["शिकायत कैसे करें?", "साइन इन करें और अपनी समस्या लिखें या बोलें। जानकारी जाँचें और पुष्टि करके भेजें।"],
    ["कौन सी भाषा इस्तेमाल करूँ?", "हिंदी, मराठी, अंग्रेज़ी या इनका मिश्रण इस्तेमाल करें। प्रोफ़ाइल में अपनी भाषा चुनें।"],
    ["मेरी शिकायत कौन देख सकता है?", "आप और संबंधित विभाग के कर्मचारी। संवेदनशील शिकायतें केवल विशेष अनुमति वाले अधिकारी देखते हैं।"],
    ["सारा सवाल क्यों पूछती है?", "जगह, तहसील, पिन कोड और तात्कालिकता की जो जानकारी बाकी है, वही पूछी जाती है।"],
    ["समस्या हल नहीं हुई तो?", "मेरी शिकायतें में शिकायत खोलें और बताएँ कि समस्या अभी भी है। शिकायत फिर से विभाग को भेजी जाएगी।"],
    ["क्या एआई फैसला करता है?", "एआई सुझाव देता है। लोग निर्णय लेते हैं। शिकायत आप ही बंद कर सकते हैं।"],
  ] : lang === "mr" ? [
    ["तक्रार कशी करायची?", "साइन इन करा आणि तुमची समस्या लिहा किंवा बोला. तपशील तपासून खात्री करा आणि पाठवा."],
    ["कोणती भाषा वापरू शकतो?", "मराठी, हिंदी, इंग्रजी किंवा त्यांचे मिश्रण वापरा. प्रोफाइलमध्ये तुमची भाषा निवडा."],
    ["माझी तक्रार कोण पाहू शकते?", "तुम्ही आणि संबंधित विभागाचे कर्मचारी. संवेदनशील तक्रारी केवळ विशेष परवानगी असलेले अधिकारी पाहतात."],
    ["सारा प्रश्न का विचारते?", "ठिकाण, तालुका, पिन कोड आणि तातडी यांपैकी जी माहिती राहिली आहे तीच विचारली जाते."],
    ["समस्या सुटली नसेल तर?", "माझ्या तक्रारींमध्ये तक्रार उघडा आणि समस्या कायम असल्याचे कळवा. तक्रार पुन्हा विभागाकडे जाईल."],
    ["एआय निर्णय घेते का?", "एआय सूचना देते. माणसे निर्णय घेतात. तक्रार फक्त तुम्हीच बंद करू शकता."],
  ] : [
    ["How do I report a problem?", "Sign in, open Report a problem and describe it in your own words, typed or spoken. SARA shows you what it understood. Nothing is sent until you press Confirm and submit."],
    ["Which languages can I use?", "English, हिंदी and मराठी, or a mix. Change your preferred language in Profile after signing in."],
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
