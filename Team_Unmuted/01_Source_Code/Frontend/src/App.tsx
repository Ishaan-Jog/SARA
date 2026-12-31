import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { CitizenLayout } from "./components/CitizenLayout";
import { StaffLayout } from "./components/StaffLayout";
import { Spinner } from "./components/ui";
import { isStaff, useAuth } from "./lib/auth";
import type { Role } from "./lib/types";
import { Home } from "./pages/citizen/Home";
import { SignIn } from "./pages/citizen/SignIn";
import { Help } from "./pages/citizen/Help";
import { useI18n } from "./lib/i18n";
import { Profile } from "./pages/Profile";
import { Report } from "./pages/citizen/Report";
import { MyComplaints } from "./pages/citizen/MyComplaints";
import { ComplaintDetail } from "./pages/citizen/ComplaintDetail";
import { PublicStatus } from "./pages/citizen/Status";

// Staff screens (and the charts library) load only when staff open them.
const Overview = lazy(() => import("./pages/staff/Overview").then((m) => ({ default: m.Overview })));
const Grievances = lazy(() => import("./pages/staff/Grievances").then((m) => ({ default: m.Grievances })));
const CaseAnalysis = lazy(() => import("./pages/staff/CaseAnalysis").then((m) => ({ default: m.CaseAnalysis })));
const Review = lazy(() => import("./pages/staff/Review").then((m) => ({ default: m.Review })));
const Sla = lazy(() => import("./pages/staff/Sla").then((m) => ({ default: m.Sla })));
const Duplicates = lazy(() => import("./pages/staff/Duplicates").then((m) => ({ default: m.Duplicates })));
const AgentRuns = lazy(() => import("./pages/staff/AgentRuns").then((m) => ({ default: m.AgentRuns })));
const Outbox = lazy(() => import("./pages/staff/Outbox").then((m) => ({ default: m.Outbox })));
const EvidenceReviews = lazy(() => import("./pages/staff/EvidenceReviews").then((m) => ({ default: m.EvidenceReviews })));
const LivePolicy = lazy(() => import("./pages/staff/LivePolicy").then((m) => ({ default: m.LivePolicy })));
const Followups = lazy(() => import("./pages/staff/Followups").then((m) => ({ default: m.Followups })));
const Hotspots = lazy(() => import("./pages/staff/Hotspots").then((m) => ({ default: m.Hotspots })));
const Security = lazy(() => import("./pages/staff/Security").then((m) => ({ default: m.Security })));

/** Chooses which screens to show. The API enforces every permission itself. */
function RequireRole({ roles, children }: { roles: Role[]; children: ReactNode }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  const { t } = useI18n();
  if (loading) return <div className="mx-auto max-w-6xl px-4"><Spinner label={t("loading")} /></div>;
  if (!user) return <Navigate to="/signin" replace state={{ from: location.pathname }} />;
  if (!roles.includes(user.role)) return <Navigate to={isStaff(user) ? "/staff" : "/"} replace />;
  return <>{children}</>;
}

export function App() {
  const { t } = useI18n();
  return (
    <Routes>
      <Route element={<CitizenLayout />}>
        <Route index element={<Home />} />
        <Route path="signin" element={<SignIn />} />
        <Route path="status" element={<PublicStatus />} />
        <Route path="help" element={<Help />} />
        <Route path="profile" element={<RequireRole roles={["citizen", "officer", "admin"]}><Profile /></RequireRole>} />
        <Route path="report" element={<RequireRole roles={["citizen"]}><Report /></RequireRole>} />
        <Route path="my" element={<RequireRole roles={["citizen"]}><MyComplaints /></RequireRole>} />
        <Route path="my/:id" element={<RequireRole roles={["citizen"]}><ComplaintDetail /></RequireRole>} />
      </Route>
      <Route path="staff" element={<RequireRole roles={["officer", "admin"]}><Suspense fallback={<div className="p-8"><Spinner label={t("loading")} /></div>}><StaffLayout /></Suspense></RequireRole>}>
        <Route index element={<Overview />} />
        <Route path="grievances" element={<Grievances />} />
        <Route path="grievances/:id" element={<CaseAnalysis />} />
        <Route path="review" element={<Review />} />
        <Route path="sla" element={<RequireRole roles={["admin"]}><Sla /></RequireRole>} />
        <Route path="duplicates" element={<RequireRole roles={["admin"]}><Duplicates /></RequireRole>} />
        <Route path="agents" element={<RequireRole roles={["admin"]}><AgentRuns /></RequireRole>} />
        <Route path="outbox" element={<RequireRole roles={["admin"]}><Outbox /></RequireRole>} />
        <Route path="evidence" element={<RequireRole roles={["admin"]}><EvidenceReviews /></RequireRole>} />
        <Route path="hotspots" element={<Hotspots />} />
        <Route path="followups" element={<Followups />} />
        <Route path="policy" element={<RequireRole roles={["admin"]}><LivePolicy /></RequireRole>} />
        <Route path="security" element={<RequireRole roles={["admin"]}><Security /></RequireRole>} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
