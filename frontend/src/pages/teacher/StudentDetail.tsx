import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Mail } from "lucide-react";
import { api, ApiError } from "../../lib/api";
import { formatDate, formatDateTime } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";
import { gradeLabel } from "../../components/GradePanel";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { EmptyState, ErrorState } from "../../components/ui/Feedback";
import { inputClass } from "../../components/ui/Field";
import { Avatar, PageHeader, Section, StatStrip } from "../../components/ui/Layout";
import { Progress } from "../../components/ui/Progress";
import { PageLoader } from "../../components/ui/Spinner";
import { WorkStateBadge } from "../../components/ui/StatusBadges";
import { useToast } from "../../components/ui/Toast";
import { NotFound } from "../NotFound";

export default function StudentDetail() {
  const id = Number(useParams().id);
  const toast = useToast();
  const perf = useAsync(() => api.teacher.student(id), [id]);
  const courses = useAsync(() => api.teacher.courses());
  const [courseId, setCourseId] = useState<number | "">("");
  const [enrolling, setEnrolling] = useState(false);

  if (perf.loading && !perf.data) return <PageLoader />;
  if (perf.error) return (perf.error as ApiError).status === 404 ? <NotFound inApp /> : <ErrorState error={perf.error} onRetry={perf.reload} />;
  const { student, rows, average_percentage, completed, total } = perf.data!;
  const enrolledIds = new Set(student.courses.map((c) => c.id));
  const available = (courses.data ?? []).filter((c) => !enrolledIds.has(c.id));
  const graded = rows.filter((r) => r.state === "graded").length;
  const missing = rows.filter((r) => r.state === "missing").length;

  const enroll = async () => {
    if (courseId === "") return;
    setEnrolling(true);
    try {
      await api.teacher.enroll(courseId, { student_ids: [id] });
      toast("success", `${student.full_name} was enrolled.`);
      setCourseId("");
      perf.reload();
    } catch (e) {
      toast("error", e instanceof ApiError ? e.message : "Could not enroll the student.");
    } finally {
      setEnrolling(false);
    }
  };

  return (
    <>
      <PageHeader back={{ to: "/teacher/students", label: "Students" }} title={student.full_name} description={<a href={`mailto:${student.email}`} className="inline-flex items-center gap-1 hover:text-accent"><Mail size={13} />{student.email}</a>} />
      <div className="space-y-6">
        <StatStrip
          items={[
            { label: "Completed", value: <>{completed}<span className="text-base font-normal text-ink-3">/{total}</span></>, hint: <Progress value={completed} max={total} className="mt-1.5" /> },
            { label: "Average grade", value: average_percentage !== null ? `${average_percentage}%` : "—", hint: `${graded} graded` },
            { label: "Missing", value: missing, hint: "Past deadline, nothing submitted" },
            { label: "Submissions", value: student.submission_count, hint: student.last_submission_at ? `Last ${formatDate(student.last_submission_at)}` : "None yet" },
          ]}
        />
        <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,1fr)_300px]">
          <Section title="Assignments in your courses">
            {rows.length === 0 ? (
              <EmptyState title="Nothing to show yet">
                {student.courses.length ? "No published assignments in this student's courses yet." : "This student isn't enrolled in any of your courses."}
              </EmptyState>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[560px] text-sm">
                  <thead>
                    <tr className="border-b border-line text-left text-xs text-ink-3">
                      <th className="px-4 py-2 font-medium">Assignment</th>
                      <th className="px-4 py-2 font-medium">Status</th>
                      <th className="px-4 py-2 text-right font-medium">Marks</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {rows.map((r) => (
                      <tr key={r.assignment_id} className="hover:bg-canvas/60">
                        <td className="px-4 py-2.5">
                          <Link to={`/teacher/assignments/${r.assignment_id}`} className="font-medium hover:text-accent">{r.title}</Link>
                          <p className="text-xs text-ink-3">{r.course.code} · due {formatDateTime(r.deadline)}</p>
                        </td>
                        <td className="px-4 py-2.5"><WorkStateBadge state={r.state} inReview={r.grade?.status === "in_review"} /></td>
                        <td className="tabular px-4 py-2.5 text-right">{gradeLabel(r.grade, r.max_marks) ?? <span className="text-ink-3">—</span>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Section>
          <aside className="space-y-4">
            <Section>
              <div className="flex items-center gap-3 border-b border-line p-4">
                <Avatar name={student.full_name} size={40} />
                <div className="min-w-0">
                  <p className="truncate font-medium">{student.full_name}</p>
                  <p className="text-xs text-ink-3">Registered {formatDate(student.created_at)}</p>
                </div>
              </div>
              <div className="space-y-3 p-4">
                <p className="text-sm font-medium">Your courses</p>
                {student.courses.length ? (
                  <div className="flex flex-wrap gap-1.5">{student.courses.map((c) => <Link key={c.id} to={`/teacher/courses/${c.id}`}><Badge tone="accent">{c.code}</Badge></Link>)}</div>
                ) : <p className="text-sm text-ink-3">Not enrolled in any of your courses.</p>}
                {available.length > 0 && (
                  <div className="flex gap-2 pt-1">
                    <select className={`${inputClass} h-8 text-sm`} value={courseId} onChange={(e) => setCourseId(e.target.value ? Number(e.target.value) : "")} aria-label="Course to enroll in">
                      <option value="">Enroll in a course…</option>
                      {available.map((c) => <option key={c.id} value={c.id}>{c.code} · {c.name}</option>)}
                    </select>
                    <Button size="sm" onClick={enroll} loading={enrolling} disabled={courseId === ""}>Enroll</Button>
                  </div>
                )}
              </div>
            </Section>
          </aside>
        </div>
      </div>
    </>
  );
}
