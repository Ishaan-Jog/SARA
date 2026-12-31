import { useState } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import { Languages, Menu, X } from "lucide-react";
import { useAuth, isStaff } from "../lib/auth";
import { LANGS, useI18n, type Lang } from "../lib/i18n";
import { Logo } from "./Logo";
import { PendingBanner } from "./CitizenExtras";
import { AccessibilityMenu, ThemeToggle } from "./AccessibilityMenu";

export function LanguagePicker({ compact = false }: { compact?: boolean }) {
  const { lang, setLang, t } = useI18n();
  const { user, updateLanguage } = useAuth();
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  async function change(language: Lang) {
    if (!user) return setLang(language);
    setSaving(true);
    setFailed(false);
    try { await updateLanguage(language); }
    catch { setFailed(true); }
    finally { setSaving(false); }
  }
  return (
    <label className="inline-flex items-center gap-1.5 text-sm">
      <Languages className="size-4 text-muted" aria-hidden />
      <span className={compact ? "sr-only" : "sr-only sm:not-sr-only"}>{t("language")}</span>
      <select
        value={lang}
        disabled={saving} onChange={(e) => change(e.target.value as Lang)}
        className="rounded-md border border-line bg-white px-2 py-1.5 font-medium text-ink"
      >
        {LANGS.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
      </select>
      {failed && <span role="alert">{t("error_generic")}</span>}
    </label>
  );
}

export function CitizenLayout() {
  const { t } = useI18n();
  const { user, signOut } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);

  const links = [
    { to: "/", label: t("nav_home"), end: true },
    { to: "/report", label: t("nav_report") },
    { to: "/my", label: t("nav_mine") },
    { to: "/help", label: t("nav_help") },
  ];
  const linkClass = ({ isActive }: { isActive: boolean }) =>
    `rounded-md px-3 py-2 font-medium ${isActive ? "text-navy bg-sky" : "text-muted hover:text-navy"}`;

  return (
    <div className="flex min-h-dvh flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-50 focus:rounded focus:bg-white focus:px-3 focus:py-2 focus:text-ink">{t("a11y_skip_content")}</a>
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-50 focus:rounded focus:bg-white focus:px-3 focus:py-2">{t("skip_content")}</a>
      <header className="border-b border-line bg-white">
        <div className="mx-auto flex h-16 max-w-6xl items-center gap-3 px-4">
          <Link to="/" className="shrink-0" aria-label="SARA home"><Logo /></Link>
          <nav aria-label="Main" className="hidden flex-1 items-center gap-1 md:flex">
            {links.map((l) => <NavLink key={l.to} to={l.to} end={l.end} className={linkClass}>{l.label}</NavLink>)}
          </nav>
          <div className="ml-auto hidden items-center gap-2.5 md:flex">
            <LanguagePicker />
            <ThemeToggle />
            <AccessibilityMenu />
          <div className="ml-auto hidden items-center gap-3 md:flex">
            {!user && <LanguagePicker />}
            {isStaff(user) && <Link to="/staff" className="text-sm font-medium text-primary hover:underline">{t("nav_staff")}</Link>}
            {user ? (
              <div className="flex items-center gap-3">
                <Link to="/profile" className="text-sm font-semibold text-primary hover:underline">{t("profile")}</Link>
                <button className="text-sm font-semibold text-primary hover:underline" onClick={() => { signOut(); navigate("/"); }}>{t("nav_signout")}</button>
              </div>
            ) : (
              <Link to="/signin" className="rounded-md bg-navy px-4 py-2 font-semibold text-white hover:bg-navy-soft">{t("nav_signin")}</Link>
            )}
          </div>
          <div className="ml-auto flex items-center gap-1.5 md:hidden">
            <ThemeToggle />
            <AccessibilityMenu />
            <button className="rounded-md p-2" aria-expanded={open} aria-controls="mobile-nav" aria-label="Menu" onClick={() => setOpen(!open)}>
              {open ? <X className="size-6" /> : <Menu className="size-6" />}
            </button>
          </div>
          <button className="ml-auto rounded-md p-2 md:hidden" aria-expanded={open} aria-controls="mobile-nav" aria-label={t("menu")} onClick={() => setOpen(!open)}>
            {open ? <X className="size-6" /> : <Menu className="size-6" />}
          </button>
        </div>
        {open && (
          <nav id="mobile-nav" aria-label="Main" className="space-y-1 border-t border-line px-4 py-3 md:hidden" onClick={() => setOpen(false)}>
            {links.map((l) => <NavLink key={l.to} to={l.to} end={l.end} className={(s) => `block ${linkClass(s)}`}>{l.label}</NavLink>)}
            {isStaff(user) && <NavLink to="/staff" className={(s) => `block ${linkClass(s)}`}>{t("nav_staff")}</NavLink>}
            <div className="flex items-center justify-between pt-2" onClick={(e) => e.stopPropagation()}>
              {user ? <Link to="/profile" onClick={() => setOpen(false)}>{t("profile")}</Link> : <LanguagePicker compact />}
              {user
                ? <button className="font-semibold text-primary" onClick={() => { signOut(); setOpen(false); navigate("/"); }}>{t("nav_signout")}</button>
                : <Link to="/signin" className="font-semibold text-primary" onClick={() => setOpen(false)}>{t("nav_signin")}</Link>}
            </div>
          </nav>
        )}
      </header>
      <PendingBanner key={user?.id ?? "guest"} />
      <main id="main" className="flex-1">
        <Outlet />
      </main>
      <footer className="border-t border-line bg-white">
        <div className="mx-auto max-w-6xl px-4 py-6 text-sm text-muted">{t("disclaimer")}</div>
      </footer>
    </div>
  );
}
