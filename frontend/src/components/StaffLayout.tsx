import { Suspense, useState } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  Activity, AlertOctagon, Camera, FileCog, MapPinned, MessageCircleQuestion, Gauge, GitMerge, Inbox, LayoutDashboard, ListChecks, LogOut, Menu, Send, ShieldAlert, X,
} from "lucide-react";
import { useAuth } from "../lib/auth";
import { useDepartmentName } from "../lib/useDepartment";
import { Logo } from "./Logo";
import { AccessibilityMenu, ThemeToggle } from "./AccessibilityMenu";

const NAV = [
  { to: "/staff", label: "Overview", icon: LayoutDashboard, end: true, admin: false },
  { to: "/staff/grievances", label: "Grievances", icon: Inbox, admin: false },
  { to: "/staff/review", label: "Human review", icon: ListChecks, admin: false },
  { to: "/staff/hotspots", label: "Recurring hotspots", icon: MapPinned, admin: false },
  { to: "/staff/followups", label: "Silent citizens", icon: MessageCircleQuestion, admin: false },
  { to: "/staff/policy", label: "Live policy", icon: FileCog, admin: true },
  { to: "/staff/sla", label: "SLA intelligence", icon: Gauge, admin: true },
  { to: "/staff/duplicates", label: "Duplicate incidents", icon: GitMerge, admin: true },
  { to: "/staff/evidence", label: "Evidence review", icon: Camera, admin: true },
  { to: "/staff/agents", label: "Agent runs", icon: Activity, admin: true },
  { to: "/staff/outbox", label: "Notifications & actions", icon: Send, admin: true },
  { to: "/staff/security", label: "Security events", icon: ShieldAlert, admin: true },
];

export function StaffLayout() {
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
          <Icon className="size-4.5" aria-hidden /> {label}
        </NavLink>
      ))}
    </nav>
  );

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[15.5rem_1fr]">
      <a href="#staff-main" className="sr-only focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-50 focus:rounded focus:bg-white focus:px-3 focus:py-2 focus:text-ink">Skip to content</a>
      <aside className="hidden flex-col bg-navy px-3 py-5 lg:flex">
        <Link to="/staff" className="mb-6 px-3"><Logo light /></Link>
        {nav}
        <div className="mt-auto space-y-3 border-t border-white/10 px-3 pt-4 text-sm text-white/80">
          <UserChip />
          <div className="flex items-center justify-between">
            <Link to="/" className="hover:text-white">Citizen portal</Link>
            <button className="inline-flex items-center gap-1 hover:text-white" onClick={() => { signOut(); navigate("/signin"); }}>
              <LogOut className="size-4" aria-hidden /> Sign out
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
      </header>
      {open && (
        <div className="bg-navy px-3 pb-4 lg:hidden">
          {nav}
          <button className="mt-3 px-3 text-sm text-white/80" onClick={() => { signOut(); navigate("/signin"); }}>Sign out</button>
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
