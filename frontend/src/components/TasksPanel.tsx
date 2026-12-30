import { useState, type FormEvent } from "react";
import { AlertTriangle, ArrowRightLeft, GitBranch, Lock, Plus } from "lucide-react";
import { api } from "../lib/api";
import { fmtDateTime, humanize } from "../lib/format";
import type { ComplaintTask, Department, TaskStatus } from "../lib/types";
import { Badge, Button, ErrorNote, Spinner, inputClass, useLoad } from "./ui";

const STATUS_TONE: Record<TaskStatus, "neutral" | "info" | "warning" | "success" | "critical"> = {
  blocked: "neutral",
  ready: "info",
  in_progress: "warning",
  done: "success",
  escalated: "critical",
};

export function TasksPanel({ complaintId, onTaskChange }: { complaintId: number; onTaskChange?: () => void }) {
  const loaded = useLoad(
    () => Promise.all([api.tasks(complaintId), api.departments()]),
    [complaintId],
  );
  const [showAdd, setShowAdd] = useState(false);
  const [transferringId, setTransferringId] = useState<number | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  if (loaded.loading) {
    return (
      <section className="rounded-[var(--radius-panel)] border border-line bg-white p-5">
        <Spinner label="Loading department tasks…" />
      </section>
    );
  }
  if (loaded.error) {
    return (
      <section className="rounded-[var(--radius-panel)] border border-line bg-white p-5">
        <ErrorNote message={loaded.error} onRetry={loaded.reload} />
      </section>
    );
  }

  const [{ tasks, can_create, editable }, departments] = loaded.data!;
  const deptName = (id: number) => departments.find((d) => d.id === id)?.name ?? `Dept #${id}`;
  const openCount = tasks.filter((t) => t.required && t.status !== "done").length;

  async function changeStatus(taskId: number, status: TaskStatus) {
    setBusyId(taskId);
    setActionError(null);
    try {
      await api.updateTaskStatus(taskId, status);
      loaded.reload();
      onTaskChange?.();
    } catch (err) {
      setActionError((err as Error).message);
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section className="rounded-[var(--radius-panel)] border border-line bg-white">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-3">
        <div className="flex items-center gap-2.5">
          <GitBranch className="size-4 text-primary" aria-hidden />
          <h2 className="text-lg font-semibold">Tasks &amp; dependencies</h2>
          {tasks.length > 0 && (
            <Badge tone={openCount === 0 ? "success" : "warning"}>
              {openCount === 0 ? "All required done" : `${openCount} required open`}
            </Badge>
          )}
        </div>
        {can_create && <Button onClick={() => setShowAdd((v) => !v)}>
          <Plus className="size-4" aria-hidden />
          {showAdd ? "Close" : "Add task"}
        </Button>}
      </header>

      <div className="space-y-4 px-5 py-4">
        {actionError && <ErrorNote message={actionError} />}

        {can_create && showAdd && (
          <AddTaskForm
            complaintId={complaintId}
            departments={departments}
            existingTasks={tasks}
            onCreated={() => {
              setShowAdd(false);
              loaded.reload();
              onTaskChange?.();
            }}
          />
        )}

        {tasks.length === 0 ? (
          <p className="text-muted">
            No department tasks yet.
          </p>
        ) : (
          <ul className="space-y-3">
            {tasks.map((t) => (
              <li key={t.id} className={`rounded-md border p-4 ${t.loop_flagged ? "border-critical bg-critical/5" : "border-line"}`}>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-semibold tabular-nums text-muted">#{t.id}</span>
                      <span className="font-semibold text-navy">{t.title}</span>
                      <Badge tone={STATUS_TONE[t.status]}>{humanize(t.status)}</Badge>
                      {t.required && <Badge tone="neutral">Required</Badge>}
                    </div>
                    <p className="mt-1 text-sm text-muted">
                      Owner: <span className="font-medium text-ink">{t.department_name ?? deptName(t.department_id)}</span>
                      {t.deadline_at ? ` · Due ${fmtDateTime(t.deadline_at)}` : ""}
                    </p>
                  </div>

                  {editable.includes(t.id) && <div className="flex flex-wrap gap-2">
                    {t.status === "ready" && (
                      <Button busy={busyId === t.id} onClick={() => changeStatus(t.id, "in_progress")}>
                        Start
                      </Button>
                    )}
                    {(t.status === "ready" || t.status === "in_progress" || t.status === "escalated") && (
                      <Button busy={busyId === t.id} onClick={() => changeStatus(t.id, "done")}>
                        Mark done
                      </Button>
                    )}
                    {t.status !== "done" && t.status !== "escalated" && (
                      <Button onClick={() => setTransferringId(transferringId === t.id ? null : t.id)}>
                        <ArrowRightLeft className="size-3.5" aria-hidden />
                        Transfer
                      </Button>
                    )}
                  </div>}
                </div>

                {t.blocked_by_task_ids.length > 0 && (
                  <p className="mt-2 flex items-center gap-1.5 text-sm text-muted">
                    <Lock className="size-3.5" aria-hidden />
                    Waiting on task{t.blocked_by_task_ids.length > 1 ? "s" : ""}{" "}
                    {t.blocked_by_task_ids.map((id) => `#${id}`).join(", ")}
                  </p>
                )}

                {t.loop_flagged && (
                  <div className="mt-3 flex items-start gap-2 rounded-md border border-critical/40 bg-white px-3 py-2 text-sm text-critical-dark">
                    <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />
                    <span>
                      <strong>Hand-off loop detected.</strong> This task returned to a previous department with no progress. Further transfers are locked and it has been escalated to senior review
                      {t.escalated_to_id ? ` (user #${t.escalated_to_id})` : ""}.
                    </span>
                  </div>
                )}

                {t.transfers.length > 0 && (
                  <div className="mt-3 border-t border-line pt-2.5 text-xs text-muted">
                    <p className="font-medium text-ink">Hand-off history</p>
                    <ul className="mt-1 space-y-1">
                      {t.transfers.map((tr) => (
                        <li key={tr.id}>
                          {tr.from_department_name ?? deptName(tr.from_department_id)} →{" "}
                          {tr.to_department_name ?? deptName(tr.to_department_id)}: “{tr.reason}” ({fmtDateTime(tr.created_at)})
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {editable.includes(t.id) && transferringId === t.id && (
                  <TransferForm
                    task={t}
                    departments={departments}
                    onTransferred={() => {
                      setTransferringId(null);
                      loaded.reload();
                      onTaskChange?.();
                    }}
                    onCancel={() => setTransferringId(null)}
                  />
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

function AddTaskForm({
  complaintId,
  departments,
  existingTasks,
  onCreated,
}: {
  complaintId: number;
  departments: Department[];
  existingTasks: ComplaintTask[];
  onCreated: () => void;
}) {
  const [title, setTitle] = useState("");
  const [deptId, setDeptId] = useState<number>(departments[0]?.id ?? 0);
  const [deadline, setDeadline] = useState("");
  const [required, setRequired] = useState(true);
  const [deps, setDeps] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function toggleDep(id: number) {
    setDeps((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.createTask(complaintId, {
        department_id: deptId,
        title: title.trim(),
        deadline_at: deadline ? new Date(deadline).toISOString() : null,
        required,
        depends_on_task_ids: deps,
      });
      onCreated();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-3 rounded-md border border-line bg-sky/40 p-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block">
          <span className="text-sm font-medium">Task title</span>
          <input
            className={`${inputClass} mt-1`}
            required
            minLength={3}
            maxLength={200}
            placeholder="e.g. Repair road surface"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
        </label>
        <label className="block">
          <span className="text-sm font-medium">Department</span>
          <select
            className={`${inputClass} mt-1`}
            value={deptId}
            onChange={(e) => setDeptId(Number(e.target.value))}
          >
            {departments.map((d) => (
              <option key={d.id} value={d.id}>{d.name}</option>
            ))}
          </select>
        </label>
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block">
          <span className="text-sm font-medium">Deadline (optional)</span>
          <input
            type="datetime-local"
            className={`${inputClass} mt-1`}
            value={deadline}
            onChange={(e) => setDeadline(e.target.value)}
          />
        </label>
        <label className="flex items-center gap-2 self-end pb-2 text-sm font-medium">
          <input type="checkbox" checked={required} onChange={(e) => setRequired(e.target.checked)} />
          Required before case can be resolved
        </label>
      </div>

      {existingTasks.length > 0 && (
        <fieldset>
          <legend className="text-sm font-medium">Depends on (stays blocked until finished)</legend>
          <div className="mt-1.5 flex flex-wrap gap-3">
            {existingTasks.map((t) => (
              <label key={t.id} className="inline-flex items-center gap-1.5 rounded border border-line bg-white px-2.5 py-1 text-sm">
                <input type="checkbox" checked={deps.includes(t.id)} onChange={() => toggleDep(t.id)} />
                #{t.id} {t.title}
              </label>
            ))}
          </div>
        </fieldset>
      )}

      {error && <ErrorNote message={error} />}
      <div className="flex justify-end">
        <Button type="submit" busy={busy} disabled={title.trim().length < 3 || !deptId}>
          Create task
        </Button>
      </div>
    </form>
  );
}

function TransferForm({
  task,
  departments,
  onTransferred,
  onCancel,
}: {
  task: ComplaintTask;
  departments: Department[];
  onTransferred: () => void;
  onCancel: () => void;
}) {
  const options = departments.filter((d) => d.id !== task.department_id);
  const [toDept, setToDept] = useState<number>(options[0]?.id ?? 0);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.transferTask(task.id, toDept, reason.trim());
      onTransferred();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="mt-3 space-y-2.5 rounded-md border border-line bg-page p-3">
      <div className="grid gap-2 sm:grid-cols-[12rem_1fr]">
        <select
          className={inputClass}
          value={toDept}
          onChange={(e) => setToDept(Number(e.target.value))}
        >
          {options.map((d) => (
            <option key={d.id} value={d.id}>{d.name}</option>
          ))}
        </select>
        <input
          className={inputClass}
          required
          minLength={3}
          maxLength={500}
          placeholder="Reason for transfer"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
      </div>
      {error && <ErrorNote message={error} />}
      <div className="flex justify-end gap-2">
        <Button type="button" onClick={onCancel}>Cancel</Button>
        <Button type="submit" busy={busy} disabled={reason.trim().length < 3 || !toDept}>
          Confirm transfer
        </Button>
      </div>
    </form>
  );
}
