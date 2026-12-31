import { CitizenContact } from "../../components/CitizenContact";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { TasksPanel } from "../../components/TasksPanel";
import { relativeDeadline, hoursUntil, fmtDate } from "../../lib/format";
import type { ComplaintStatus } from "../../lib/types";
import { PageHeader } from "../../components/StaffLayout";
import { Table } from "../../components/staff";
import { ErrorNote, Spinner, StatusBadge, inputClass, useLoad } from "../../components/ui";

function DelegatedTasks() {
  const cases = useLoad(api.delegatedCases);
  const [selected, setSelected] = useState<number | null>(null);
  if (cases.error) return <ErrorNote message={cases.error} onRetry={cases.reload} />;
  if (!cases.data?.length) return null;
  return (
    <section className="mb-5 space-y-3">
      <label className="block font-semibold" htmlFor="delegated-case">Tasks from other departments</label>
      <select id="delegated-case" className={`${inputClass} max-w-xs`}
        value={selected && cases.data.includes(selected) ? selected : ""}
        onChange={e => setSelected(Number(e.target.value) || null)}>
        <option value="">Select a complaint number</option>
        {cases.data.map(id => <option key={id} value={id}>#{id}</option>)}
      </select>
      {selected && cases.data.includes(selected) && (
        <TasksPanel key={selected} complaintId={selected} onTaskChange={cases.reload} />
      )}
    </section>
  );
}

export function Grievances() {
  const { user } = useAuth();
  const complaints = useLoad(() => api.allComplaints());
  const categories = useLoad(() => api.categories());
  const [status, setStatus] = useState<ComplaintStatus | "">("");
  const [category, setCategory] = useState("");
  const [query, setQuery] = useState("");
  const [openOnly, setOpenOnly] = useState(true);

  const catName = (code: string | null) => categories.data?.find((c) => c.code === code)?.name ?? code ?? "—";
  const rows = useMemo(() => {
    const q = query.trim().toLowerCase().replace(/^#/, "");
    return (complaints.data ?? [])
      .filter((c) => !status || c.status === status)
      .filter((c) => !category || c.category_code === category)
      .filter((c) => !openOnly || !["Resolved", "Closed"].includes(c.status))
      .filter((c) => !q || String(c.id) === q || c.title.toLowerCase().includes(q) || c.location.locality.toLowerCase().includes(q))
      .sort((a, b) => (b.urgency - a.urgency) || Date.parse(a.created_at) - Date.parse(b.created_at));
  }, [complaints.data, status, category, query, openOnly]);
  const usedCategories = [...new Set((complaints.data ?? []).map((c) => c.category_code).filter(Boolean))] as string[];

  return (
    <>
      <PageHeader title="Grievances" description="Most urgent first. Open a row for the full AI analysis, evidence and actions." />
      {user?.role === "officer" && <DelegatedTasks />}
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <input aria-label="Search" placeholder="Search number, title or locality" className={`${inputClass} max-w-xs`} value={query} onChange={(e) => setQuery(e.target.value)} />
        <select aria-label="Status" className={`${inputClass} w-auto`} value={status} onChange={(e) => setStatus(e.target.value as ComplaintStatus | "")}>
          <option value="">Any status</option>
          {["Pending", "Assigned", "In Progress", "Resolved", "Reopened", "Closed"].map((s) => <option key={s}>{s}</option>)}
        </select>
        <select aria-label="Category" className={`${inputClass} w-auto max-w-xs`} value={category} onChange={(e) => setCategory(e.target.value)}>
          <option value="">Any category</option>
          {usedCategories.map((c) => <option key={c} value={c}>{catName(c)}</option>)}
        </select>
        <label className="inline-flex items-center gap-2"><input type="checkbox" checked={openOnly} onChange={(e) => setOpenOnly(e.target.checked)} className="size-4 accent-primary" /> Open only</label>
      </div>
      {complaints.loading && <Spinner label="Loading…" />}
      {complaints.error && <ErrorNote message={complaints.error} onRetry={complaints.reload} />}
      {complaints.data && (
        <Table head={["#", "Grievance", "Category", "Location", "Urgency", "Status", "Deadline"]} empty={rows.length === 0}>
          {rows.map((c) => {
            const h = hoursUntil(c.sla_deadline);
            const late = h !== null && h < 0 && !["Resolved", "Closed"].includes(c.status);
            return (
              <tr key={c.id} className="hover:bg-page">
                <td className="px-4 py-3 font-semibold tabular-nums"><Link to={`/staff/grievances/${c.id}`} className="text-primary hover:underline">{c.id}</Link></td>
                <td className="px-4 py-3"><Link to={`/staff/grievances/${c.id}`} className="font-medium hover:underline">{c.title}</Link><p className="text-sm text-muted">{c.department}, {fmtDate(c.created_at)}</p><CitizenContact complaint={c} /></td>
                <td className="px-4 py-3">{catName(c.category_code)}</td>
                <td className="px-4 py-3">{c.location.locality}, {c.location.taluka}</td>
                <td className="px-4 py-3 tabular-nums">{c.urgency}</td>
                <td className="px-4 py-3"><StatusBadge status={c.status} /></td>
                <td className={`px-4 py-3 text-sm ${late ? "font-semibold text-critical-dark" : "text-muted"}`}>{["Resolved", "Closed"].includes(c.status) ? "—" : relativeDeadline(c.sla_deadline)}</td>
              </tr>
            );
          })}
        </Table>
      )}
    </>
  );
}
