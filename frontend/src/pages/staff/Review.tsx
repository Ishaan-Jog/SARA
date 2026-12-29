import { useState } from "react";
import { Link } from "react-router-dom";
import { Lock } from "lucide-react";
import { api, ApiError } from "../../lib/api";
import { fmtDate, humanize, relativeDeadline } from "../../lib/format";
import { PageHeader } from "../../components/StaffLayout";
import { Table } from "../../components/staff";
import { Empty, ErrorNote, QueueBadge, Spinner, StatusBadge, useLoad } from "../../components/ui";

type Q = "HUMAN_REVIEW" | "RESTRICTED_REVIEW";

export function Review() {
  const [queue, setQueue] = useState<Q>("HUMAN_REVIEW");
  const [forbidden, setForbidden] = useState(false);
  const data = useLoad(async () => {
    setForbidden(false);
    try {
      return await api.reviewQueue(queue);
    } catch (e) {
      if (e instanceof ApiError && e.status === 403) {
        setForbidden(true);
        return [];
      }
      throw e;
    }
  }, [queue]);

  return (
    <>
      <PageHeader title="Human review" description="Cases the policy gate kept away from automatic handling. Review the evidence before acting. AI never closes, rejects or decides these." />
      <div role="tablist" className="mb-4 flex gap-2">
        {(["HUMAN_REVIEW", "RESTRICTED_REVIEW"] as Q[]).map((q) => (
          <button key={q} role="tab" aria-selected={queue === q} onClick={() => setQueue(q)}
            className={`rounded-full border px-4 py-1.5 font-medium ${queue === q ? "border-navy bg-navy text-white" : "border-line bg-white hover:border-primary"}`}>
            {q === "HUMAN_REVIEW" ? "Needs review" : "Restricted"}
          </button>
        ))}
      </div>
      {data.loading && <Spinner label="Loading queue…" />}
      {data.error && <ErrorNote message={data.error} onRetry={data.reload} />}
      {forbidden && (
        <Empty title="Restricted-case clearance required" body="Harassment, child-safety and other sensitive cases are shown only to administrators and specially cleared officers." />
      )}
      {data.data && !forbidden && (data.data.length === 0 ? (
        <Empty title="Nothing waiting" body="New cases appear here when the policy gate asks for a person to look first." />
      ) : (
        <Table head={["#", "Case", "Why it needs a person", "Urgency", "Status", "Deadline"]}>
          {data.data.map((r) => (
            <tr key={r.id} className="align-top hover:bg-page">
              <td className="px-4 py-3 font-semibold tabular-nums"><Link className="text-primary hover:underline" to={`/staff/grievances/${r.id}`}>{r.id}</Link></td>
              <td className="px-4 py-3">
                <Link className="font-medium hover:underline" to={`/staff/grievances/${r.id}`}>{r.title}</Link>
                <p className="mt-0.5 flex items-center gap-2 text-sm text-muted"><QueueBadge queue={r.queue} />{r.mask_identity && <span className="inline-flex items-center gap-1"><Lock className="size-3" aria-hidden />identity hidden</span>}{fmtDate(r.created_at)}</p>
              </td>
              <td className="max-w-md px-4 py-3"><p className="font-medium">{humanize(r.reason_code)}</p><p className="text-sm text-muted">{r.rule_text}</p></td>
              <td className="px-4 py-3 tabular-nums">{r.urgency}</td>
              <td className="px-4 py-3"><StatusBadge status={r.status} /></td>
              <td className="px-4 py-3 text-sm text-muted">{relativeDeadline(r.sla_deadline)}</td>
            </tr>
          ))}
        </Table>
      ))}
    </>
  );
}
