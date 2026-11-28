import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Download, Inbox, Search } from "lucide-react";
import { api } from "../../lib/api";
import { formatBytes, formatDateTime } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";
import { Badge } from "../../components/ui/Badge";
import { EmptyState, ErrorState } from "../../components/ui/Feedback";
import { inputClass } from "../../components/ui/Field";
import { Avatar, FileBadge, PageHeader, Section, Segmented } from "../../components/ui/Layout";
import { Skeleton } from "../../components/ui/Spinner";
import { SubmissionStatusBadge } from "../../components/ui/StatusBadges";

export default function TeacherSubmissions() {
  const [params, setParams] = useSearchParams();
  const assignmentId = params.get("assignment") ? Number(params.get("assignment")) : undefined;
  const studentId = params.get("student") ? Number(params.get("student")) : undefined;
  const view = (params.get("view") as "latest" | "all") || "latest";
  const [q, setQ] = useState("");

  const assignments = useAsync(() => api.teacher.assignments());
  const subs = useAsync(
    () => api.teacher.submissions({ assignment_id: assignmentId, student_id: studentId, latest_only: view === "latest" }),
    [assignmentId, studentId, view],
  );

  const update = (k: string, v: string | undefined) => {
    const next = new URLSearchParams(params);
    if (v) next.set(k, v);
    else next.delete(k);
    setParams(next, { replace: true });
  };

  const rows = useMemo(() => {
    const n = q.trim().toLowerCase();
    return (subs.data ?? []).filter(
      (s) => !n || s.student.full_name.toLowerCase().includes(n) || s.student.email.includes(n) || s.file_name.toLowerCase().includes(n),
    );
  }, [subs.data, q]);

  const selected = assignments.data?.find((a) => a.id === assignmentId);
  const studentName = studentId ? subs.data?.[0]?.student.full_name : undefined;

  return (
    <>
      <PageHeader
        title="Submissions"
        description={selected ? <>For <span className="text-ink">{selected.title}</span> · due {formatDateTime(selected.deadline)}</> : "Files students have submitted to your assignments."}
      />
      {subs.error ? (
        <ErrorState error={subs.error} onRetry={subs.reload} />
      ) : (
        <Section>
          <div className="flex flex-col gap-3 border-b border-line p-3 lg:flex-row lg:items-center lg:justify-between">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <select
                className={`${inputClass} h-8 w-full pr-8 text-sm sm:w-72`}
                value={assignmentId ?? ""}
                onChange={(e) => update("assignment", e.target.value || undefined)}
                aria-label="Filter by assignment"
              >
                <option value="">All assignments</option>
                {assignments.data?.map((a) => (
                  <option key={a.id} value={a.id}>{a.title}</option>
                ))}
              </select>
              <Segmented
                value={view}
                onChange={(v) => update("view", v === "latest" ? undefined : v)}
                options={[
                  { value: "latest", label: "Latest attempt" },
                  { value: "all", label: "All attempts" },
                ]}
              />
            </div>
            <div className="relative lg:w-60">
              <Search size={15} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-3" />
              <input className={`${inputClass} h-8 pl-8 text-sm`} placeholder="Search student or file" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search submissions" />
            </div>
          </div>
          {studentId && (
            <div className="flex items-center justify-between gap-2 border-b border-line bg-accent-soft/50 px-4 py-2 text-sm">
              <span>Showing submissions from <span className="font-medium">{studentName ?? "this student"}</span></span>
              <button onClick={() => update("student", undefined)} className="text-accent hover:underline">Clear</button>
            </div>
          )}

          {subs.loading ? (
            <div className="space-y-3 p-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-12" />)}</div>
          ) : rows.length === 0 ? (
            <EmptyState icon={<Inbox size={18} />} title={subs.data?.length ? "No matching submissions" : "No submissions yet"}>
              {subs.data?.length ? "Try a different search." : selected ? "No student has submitted this assignment yet." : "When students upload files to your assignments, they'll appear here."}
            </EmptyState>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[840px] text-sm">
                <thead>
                  <tr className="border-b border-line text-left text-xs text-ink-3">
                    <th className="px-4 py-2 font-medium">Student</th>
                    {!assignmentId && <th className="px-4 py-2 font-medium">Assignment</th>}
                    <th className="px-4 py-2 font-medium">File</th>
                    <th className="px-4 py-2 font-medium">Submitted</th>
                    <th className="px-4 py-2 font-medium">Status</th>
                    <th className="px-4 py-2 text-right font-medium">Grade</th>
                    <th className="w-12 px-2 py-2"><span className="sr-only">Download</span></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {rows.map((s) => (
                    <tr key={s.id} className="hover:bg-canvas/60">
                      <td className="px-4 py-2.5">
                        <Link to={`/teacher/submissions/${s.id}`} className="flex items-center gap-2.5">
                          <Avatar name={s.student.full_name} size={28} />
                          <span className="min-w-0">
                            <span className="block truncate font-medium text-ink hover:text-accent">{s.student.full_name}</span>
                            <span className="block truncate text-xs text-ink-3">{s.student.email}</span>
                          </span>
                        </Link>
                      </td>
                      {!assignmentId && <td className="max-w-[220px] truncate px-4 py-2.5 text-ink-2"><Link to={`/teacher/assignments/${s.assignment.id}`} className="hover:text-accent">{s.assignment.title}</Link></td>}
                      <td className="px-4 py-2.5">
                        <div className="flex items-center gap-2">
                          <FileBadge name={s.file_name} />
                          <div className="min-w-0">
                            <p className="max-w-[180px] truncate text-ink" title={s.file_name}>{s.file_name}</p>
                            <p className="text-xs text-ink-3">
                              {formatBytes(s.file_size)} · #{s.attempt}
                              {view === "all" && s.is_latest && <Badge tone="accent" className="ml-1.5 h-[18px]">Latest</Badge>}
                            </p>
                          </div>
                        </div>
                      </td>
                      <td className="tabular whitespace-nowrap px-4 py-2.5 text-ink-2">{formatDateTime(s.submitted_at)}</td>
                      <td className="px-4 py-2.5"><SubmissionStatusBadge status={s.status} /></td>
                      <td className="tabular whitespace-nowrap px-4 py-2.5 text-right">
                        {s.grade?.marks != null ? (
                          <Link to={`/teacher/submissions/${s.id}`} className="hover:text-accent">
                            {s.grade.marks}/{s.assignment.max_marks}
                            {s.grade.status === "in_review" && <span className="block text-2xs text-ink-3">not released</span>}
                          </Link>
                        ) : s.is_latest ? (
                          <Link to={`/teacher/submissions/${s.id}`} className="font-medium text-accent hover:underline">Grade</Link>
                        ) : <span className="text-ink-3">—</span>}
                      </td>
                      <td className="px-2 py-2.5 text-right">
                        <a href={api.teacher.fileUrl(s.id)} className="inline-flex h-7 w-7 items-center justify-center rounded text-ink-3 hover:bg-subtle hover:text-ink" aria-label={`Download ${s.file_name}`} title="Download">
                          <Download size={15} />
                        </a>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {!subs.loading && rows.length > 0 && (
            <p className="border-t border-line px-4 py-2.5 text-xs text-ink-3">
              {rows.length} {rows.length === 1 ? "submission" : "submissions"}
              {view === "latest" && " · showing each student's latest attempt"}
            </p>
          )}
        </Section>
      )}
    </>
  );
}
