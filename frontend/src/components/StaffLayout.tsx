import { Suspense, useState } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  Activity, AlertOctagon, Camera, FileCog, MapPinned, MessageCircleQuestion, Gauge, GitMerge, Inbox, LayoutDashboard, ListChecks, LogOut, Menu, Send, ShieldAlert, X,
} from "lucide-react";
import { useI18n } from "../lib/i18n";
import { useAuth } from "../lib/auth";
import { useDepartmentName } from "../lib/useDepartment";
import { Logo } from "./Logo";
import { AccessibilityMenu, ThemeToggle } from "./AccessibilityMenu";

const NAV = [
  { to: "/staff", label: { en: "Overview", hi: "अवलोकन", mr: "आढावा" }, icon: LayoutDashboard, end: true, admin: false },
  { to: "/staff/grievances", label: { en: "Grievances", hi: "शिकायतें", mr: "तक्रारी" }, icon: Inbox, admin: false },
  { to: "/staff/review", label: { en: "Human review", hi: "मानवीय समीक्षा", mr: "मानवी तपासणी" }, icon: ListChecks, admin: false },
  { to: "/staff/hotspots", label: { en: "Recurring hotspots", hi: "बार-बार प्रभावित क्षेत्र", mr: "वारंवार प्रभावित ठिकाणे" }, icon: MapPinned, admin: false },
  { to: "/staff/followups", label: { en: "Silent citizens", hi: "लंबित जवाब", mr: "प्रलंबित प्रतिसाद" }, icon: MessageCircleQuestion, admin: false },
  { to: "/staff/policy", label: { en: "Live policy", hi: "सक्रिय नीति", mr: "सक्रिय धोरण" }, icon: FileCog, admin: true },
  { to: "/staff/sla", label: { en: "SLA intelligence", hi: "समय सीमा", mr: "कालमर्यादा" }, icon: Gauge, admin: true },
  { to: "/staff/duplicates", label: { en: "Duplicate incidents", hi: "मिलती-जुलती घटनाएँ", mr: "समान घटना" }, icon: GitMerge, admin: true },
  { to: "/staff/evidence", label: { en: "Evidence review", hi: "सबूतों की समीक्षा", mr: "पुरावे तपासा" }, icon: Camera, admin: true },
  { to: "/staff/agents", label: { en: "Agent runs", hi: "एजेंट गतिविधि", mr: "एजंटची कामे" }, icon: Activity, admin: true },
  { to: "/staff/outbox", label: { en: "Notifications & actions", hi: "सूचनाएँ और कार्रवाई", mr: "सूचना आणि कृती" }, icon: Send, admin: true },
  { to: "/staff/security", label: { en: "Security events", hi: "सुरक्षा घटनाएँ", mr: "सुरक्षा घटना" }, icon: ShieldAlert, admin: true },
];

export function StaffLayout() {
  const { t, lang } = useI18n();
  const { user, signOut } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const items = NAV.filter((n) => !n.admin || user?.role === "admin");

  const nav = (
    <nav aria-label="Workspace" className="space-y-0.5">
      {items.map(({ to, label, icon: Icon, end }) => (
        <NavLink
          key={to}
          to={to}
          end={end}
          onClick={() => setOpen(false)}
          className={({ isActive }) =>
            `flex items-center gap-3 rounded-md px-3 py-2 text-[0.95rem] font-medium ${isActive ? "bg-white/12 text-white" : "text-white/70 hover:bg-white/6 hover:text-white"}`
          }
        >
          <Icon className="size-4.5" aria-hidden /> {label[lang]}
        </NavLink>
      ))}
    </nav>
  );

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[15.5rem_1fr]">
      <a href="#staff-main" className="sr-only focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-50 focus:rounded focus:bg-white focus:px-3 focus:py-2 focus:text-ink">Skip to content</a>
      <a href="#staff-main" className="sr-only focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-50 focus:rounded focus:bg-white focus:px-3 focus:py-2">{t("skip_content")}</a>
      <aside className="hidden flex-col bg-navy px-3 py-5 lg:flex">
        <Link to="/staff" className="mb-6 px-3"><Logo light /></Link>
        {nav}
        <div className="mt-auto space-y-3 border-t border-white/10 px-3 pt-4 text-sm text-white/80">
          <UserChip />
          <Link className="block text-white" to="/profile">{t("profile")}</Link>
          <div className="flex items-center justify-between">
            <Link to="/" className="hover:text-white">{t("portal")}</Link>
            <button className="inline-flex items-center gap-1 hover:text-white" onClick={() => { signOut(); navigate("/signin"); }}>
              <LogOut className="size-4" aria-hidden /> {t("nav_signout")}
            </button>
          </div>
        </div>
      </aside>

      <header className="flex h-14 items-center gap-2 bg-navy px-3 lg:hidden">
        <button aria-label="Menu" aria-expanded={open} className="text-white" onClick={() => setOpen(!open)}>
          {open ? <X className="size-6" /> : <Menu className="size-6" />}
        </button>
        <Logo light />
        <div className="ml-auto flex items-center gap-1.5">
          <ThemeToggle light />
          <AccessibilityMenu light />
          <span className="hidden text-sm text-white/80 sm:inline">{user?.username}</span>
        </div>
      <header className="flex h-14 items-center gap-3 bg-navy px-4 lg:hidden">
        <button aria-label={t("menu")} aria-expanded={open} className="text-white" onClick={() => setOpen(!open)}>
          {open ? <X className="size-6" /> : <Menu className="size-6" />}
        </button>
        <Logo light />
        <Link to="/profile" className="ml-auto text-sm text-white">{t("profile")}</Link>
      </header>
      {open && (
        <div className="bg-navy px-3 pb-4 lg:hidden">
          {nav}
          <button className="mt-3 px-3 text-sm text-white/80" onClick={() => { signOut(); navigate("/signin"); }}>{t("nav_signout")}</button>
        </div>
      )}

      <div className="flex min-w-0 flex-col">
        <div className="hidden h-14 items-center justify-end gap-2 border-b border-line bg-white px-8 lg:flex">
          <ThemeToggle />
          <AccessibilityMenu />
        </div>
        <main id="staff-main" className="min-w-0 flex-1 px-4 py-6 sm:px-8">
          <Suspense fallback={<p className="py-8 text-muted">Loading…</p>}>
            <Outlet />
          </Suspense>
        </main>
      </div>
      <main id="staff-main" className="min-w-0 px-4 py-6 sm:px-8">
        <Suspense fallback={<p className="py-8 text-muted">{t("loading")}</p>}>
          <Outlet />
        </Suspense>
      </main>
    </div>
  );
}

function UserChip() {
  const { user } = useAuth();
  const department = useDepartmentName(user?.department_id);
  if (!user) return null;
  return (
    <div>
      <p className="font-semibold text-white">{user.username}</p>
      <p className="flex items-center gap-1.5">
        {user.role === "admin" ? <AlertOctagon className="size-3.5 text-saffron" aria-hidden /> : null}
        {user.role === "admin" ? "Administrator" : `Officer, ${department ?? (user.department_id ? "loading department…" : "no department")}`}
      </p>
    </div>
  );
}

export function PageHeader({ title, description, actions }: { title: string; description?: string; actions?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-bold text-navy sm:text-[1.75rem]">{title}</h1>
        {description && <p className="mt-1 max-w-3xl text-muted">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}
