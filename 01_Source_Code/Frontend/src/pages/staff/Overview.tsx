import { useMemo } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { useDepartmentName } from "../../lib/useDepartment";
import type { ComplaintStatus } from "../../lib/types";
import { PageHeader } from "../../components/StaffLayout";
import { ErrorNote, Panel, Spinner, useLoad } from "../../components/ui";

const STATUSES: ComplaintStatus[] = ["Pending", "Assigned", "In Progress", "Resolved", "Reopened", "Closed"];

export function Overview() {
  const { user } = useAuth();
  const admin = user?.role === "admin";
  const department = useDepartmentName(user?.department_id);
  const complaints = useLoad(() => api.allComplaints());
  const categories = useLoad(() => api.categories());
  const review = useLoad(() => api.reviewQueue("HUMAN_REVIEW"));
  // Restricted cases are visible only with clearance; a 403 simply means "not for you".
  const restricted = useLoad(() => api.reviewQueue("RESTRICTED_REVIEW").catch(() => null));
  const alerts = useLoad(() => (admin ? api.slaAlerts() : Promise.resolve(null)), [admin]);
  const runs = useLoad(() => (admin ? api.agentRuns("needs_review") : Promise.resolve(null)), [admin]);

  const byStatus = useMemo(() => STATUSES.map((s) => ({ name: s, count: (complaints.data ?? []).filter((c) => c.status === s).length })), [complaints.data]);
  const byCategory = useMemo(() => {
    const m = new Map<string, number>();
    for (const c of complaints.data ?? []) {
      const name = categories.data?.find((x) => x.code === c.category_code)?.name ?? c.category_code ?? "Unknown";
      m.set(name, (m.get(name) ?? 0) + 1);
    }
    return [...m.entries()].map(([name, count]) => ({ name, count })).sort((a, b) => b.count - a.count).slice(0, 8);
  }, [complaints.data, categories.data]);

  const total = complaints.data?.length ?? 0;
  const open = (complaints.data ?? []).filter((c) => !["Resolved", "Closed"].includes(c.status)).length;
  const tiles = [
    { label: "Grievances you can see", value: total, to: "/staff/grievances" },
    { label: "Open", value: open, to: "/staff/grievances" },
    { label: "Waiting for human review", value: review.data?.length, to: "/staff/review" },
    ...(restricted.data ? [{ label: "Restricted cases waiting", value: restricted.data.length, to: "/staff/review" }] : []),
    ...(admin ? [
      { label: "Active SLA alerts", value: alerts.data?.length, to: "/staff/sla" },
      { label: "Agent runs needing review", value: runs.data?.length, to: "/staff/agents" },
    ] : []),
  ];

  return (
    <>
      <PageHeader title="Overview" description={admin ? "All departments." : `Grievances for ${department ?? "your department"}.`} />
      {complaints.error && <ErrorNote message={complaints.error} onRetry={complaints.reload} />}
      <ul className="grid gap-px overflow-hidden rounded-[var(--radius-panel)] border border-line bg-line sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-6">
        {tiles.map((x) => (
          <li key={x.label} className="bg-white hover:bg-page">
            <Link to={x.to} className="block h-full px-5 py-4">
              <span className="block text-sm text-muted">{x.label}</span>
              <span className="block mt-1 text-3xl font-bold tabular-nums text-navy">{x.value ?? "—"}</span>
            </Link>
          </li>
        ))}
      </ul>
      {complaints.loading ? <Spinner label="Loading grievances…" /> : (
        <div className="mt-6 grid gap-6 xl:grid-cols-2">
          <Panel title="By status">
            {total === 0 ? <p className="text-muted">No grievances yet.</p> : <MiniBars data={byStatus} />}
          </Panel>
          <Panel title="Most reported problems">
            {total === 0 ? <p className="text-muted">No grievances yet.</p> : <MiniBars data={byCategory} horizontal />}
          </Panel>
        </div>
      )}
    </>
  );
}

function MiniBars({ data, horizontal = false }: { data: { name: string; count: number }[]; horizontal?: boolean }) {
  const tooltipStyle = {
    backgroundColor: "var(--chart-tooltip-bg)",
    borderColor: "var(--color-line)",
    borderRadius: "var(--radius-control)",
    color: "var(--color-ink)",
  };
  const labelStyle = { color: "var(--color-ink)", fontWeight: 600 };
  const itemStyle = { color: "var(--color-ink)" };
  const cursorStyle = { fill: "var(--chart-cursor)" };

  return (
    <div className="h-64" role="img" aria-label={data.map((d) => `${d.name}: ${d.count}`).join(", ")}>
      <ResponsiveContainer>
        {horizontal ? (
          <BarChart data={data} layout="vertical" margin={{ left: 8, right: 16 }}>
            <CartesianGrid horizontal={false} stroke="var(--chart-grid)" />
            <XAxis type="number" allowDecimals={false} tick={{ fill: "var(--color-muted)", fontSize: 13 }} stroke="var(--chart-grid)" />
            <YAxis type="category" dataKey="name" width={170} tick={{ fill: "var(--color-ink)", fontSize: 13 }} stroke="var(--chart-grid)" />
            <Tooltip cursor={cursorStyle} contentStyle={tooltipStyle} labelStyle={labelStyle} itemStyle={itemStyle} />
            <Bar dataKey="count" fill="var(--color-primary)" radius={[0, 4, 4, 0]} barSize={18} />
          </BarChart>
        ) : (
          <BarChart data={data} margin={{ right: 8 }}>
            <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
            <XAxis dataKey="name" tick={{ fill: "var(--color-ink)", fontSize: 13 }} interval={0} stroke="var(--chart-grid)" />
            <YAxis allowDecimals={false} tick={{ fill: "var(--color-muted)", fontSize: 13 }} width={32} stroke="var(--chart-grid)" />
            <Tooltip cursor={cursorStyle} contentStyle={tooltipStyle} labelStyle={labelStyle} itemStyle={itemStyle} />
            <Bar dataKey="count" fill="var(--color-teal)" radius={[4, 4, 0, 0]} barSize={36} />
          </BarChart>
        )}
      </ResponsiveContainer>
    </div>
  );
}
