import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../lib/api";
import { fmtDateTime } from "../../lib/format";
import type { EvidenceStatus } from "../../lib/types";
import { PageHeader } from "../../components/StaffLayout";
import { Table } from "../../components/staff";
import { statusLabel, verdictMeta } from "../../components/Evidence";
import { Badge, Empty, ErrorNote, Spinner, useLoad } from "../../components/ui";

const FILTERS: EvidenceStatus[] = ["pending", "approved", "rejected", "not_required"];

export function EvidenceReviews() {
  const [status, setStatus] = useState<EvidenceStatus>("pending");
  const reviews = useLoad(() => api.evidenceReviews(status), [status]);
  return (
    <>
      <PageHeader title="Evidence review" description="Repair photos the automated checks could not accept on their own: possible reuse, a cropped copy, another location, a photo older than the complaint, or missing details. Open the case to see the photos and decide. Missing metadata alone is not proof of cheating." />
      <div role="tablist" className="mb-4 flex flex-wrap gap-2">
        {FILTERS.map((f) => (
          <button key={f} role="tab" aria-selected={status === f} onClick={() => setStatus(f)}
            className={`rounded-full border px-4 py-1.5 font-medium ${status === f ? "border-navy bg-navy text-white" : "border-line bg-white hover:border-primary"}`}>
            {f === "pending" ? "Waiting" : f === "not_required" ? "Plausible" : f === "approved" ? "Approved" : "Rejected"}
          </button>
        ))}
      </div>
      {reviews.loading && <Spinner label="Loading…" />}
      {reviews.error && <ErrorNote message={reviews.error} onRetry={reviews.reload} />}
      {reviews.data && reviews.data.length === 0 && <Empty title="Nothing here" body={status === "pending" ? "No evidence is waiting for review." : undefined} />}
      {reviews.data && reviews.data.length > 0 && (
        <Table head={["Case", "Result", "Why", "Checked", "Status"]}>
          {reviews.data.map((r) => (
            <tr key={r.id} className="align-top hover:bg-page">
              <td className="px-4 py-3"><Link className="font-semibold text-primary hover:underline" to={`/staff/grievances/${r.complaint_id}`}>#{r.complaint_id}</Link></td>
              <td className="px-4 py-3"><Badge tone={verdictMeta[r.verdict].tone}>{verdictMeta[r.verdict].label}</Badge></td>
              <td className="max-w-lg px-4 py-3 text-sm">
                {[...(r.findings?.suspicious ?? []), ...(r.findings?.uncertain ?? [])].slice(0, 3).map((f) => <p key={f.code}>{f.text}</p>)}
              </td>
              <td className="px-4 py-3 text-sm text-muted">{fmtDateTime(r.created_at)}</td>
              <td className="px-4 py-3 text-sm">{statusLabel[r.status]}{r.review_note && <p className="text-muted">{r.review_note}</p>}</td>
            </tr>
          ))}
        </Table>
      )}
    </>
  );
}
