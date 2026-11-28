import { useNavigate, useParams } from "react-router-dom";
import { useState } from "react";
import { CalendarCheck2, KeyRound, Lock, LogOut } from "lucide-react";
import { Button } from "../../components/ui/Button";
import { api } from "../../lib/api";
import { dueLabel, formatDate, pluralize } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";
import { CourseCodeTile, EnrollButton, UnenrollDialog } from "../../components/CourseEnroll";
import { DeadlineRow } from "../../components/DeadlineRow";
import { EmptyState, ErrorState } from "../../components/ui/Feedback";
import { DetailList, PageHeader, Section } from "../../components/ui/Layout";
import { PageLoader, Skeleton } from "../../components/ui/Spinner";
import { AssignmentStateBadge } from "../../components/ui/StatusBadges";
import { NotFound } from "../NotFound";

export default function StudentCourseDetail() {
  const id = Number(useParams().id);
  const course = useAsync(() => api.student.course(id), [id]);
  const enrolled = !!course.data?.is_enrolled;
  const work = useAsync(() => (enrolled ? api.student.courseAssignments(id) : Promise.resolve(null)), [id, enrolled]);
  const [leaving, setLeaving] = useState(false);
  const navigate = useNavigate();

  if (course.error && "status" in course.error && (course.error as { status: number }).status === 404) return <NotFound inApp />;
  if (course.error) return <ErrorState error={course.error} onRetry={course.reload} />;
  if (!course.data) return <PageLoader label="Loading course" />;
  const c = course.data;

  return (
    <>
      <PageHeader
        back={enrolled ? { to: "/student/courses", label: "My courses" } : { to: "/student/courses/explore", label: "Explore courses" }}
        title={<span className="flex items-center gap-3"><CourseCodeTile code={c.code} size="lg" /><span>{c.name}</span></span>}
        description={<>Taught by {c.instructor.full_name}{c.instructor.department ? ` · ${c.instructor.department}` : ""}</>}
        actions={
          <>
            <EnrollButton course={c} onEnrolled={(n) => course.setData(n)} />
            {enrolled && <Button size="sm" icon={<LogOut size={14} />} onClick={() => setLeaving(true)}>Unenroll</Button>}
          </>
        }
      />
      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,1fr)_300px]">
        <div className="space-y-6">
          <Section title="About this course">
            <p className="whitespace-pre-line p-4 text-sm leading-relaxed text-ink-2">{c.description || "The instructor hasn't added a description yet."}</p>
          </Section>
          <Section title={<>Assignments {enrolled && work.data && <span className="tabular font-normal text-ink-3">{work.data.length}</span>}</>}>
            {!enrolled ? (
              <EmptyState icon={<Lock size={18} />} title="Enroll to see assignments">
                {c.enrollment_open
                  ? c.requires_code
                    ? "This course needs an enrollment code from your instructor."
                    : "Enroll to see this course's assignments and submit your work."
                  : "Enrollment for this course is closed. Ask your instructor to add you."}
              </EmptyState>
            ) : work.error ? (
              <ErrorState error={work.error} onRetry={work.reload} />
            ) : !work.data ? (
              <div className="space-y-3 p-4">{[0, 1].map((i) => <Skeleton key={i} className="h-11" />)}</div>
            ) : work.data.length === 0 ? (
              <EmptyState icon={<CalendarCheck2 size={18} />} title="No assignments yet">
                When {c.instructor.full_name} publishes an assignment in {c.code}, it will appear here and on your dashboard.
              </EmptyState>
            ) : (
              <ul className="divide-y divide-line">
                {work.data.map((a) => (
                  <DeadlineRow
                    key={a.id}
                    to={`/student/assignments/${a.id}`}
                    deadline={a.deadline}
                    title={a.title}
                    meta={`${a.max_marks} marks · ${dueLabel(a.deadline)}`}
                    right={<AssignmentStateBadge a={a} />}
                  />
                ))}
              </ul>
            )}
          </Section>
        </div>
        <Section>
          <DetailList
            items={[
              { label: "Course code", value: c.code },
              { label: "Instructor", value: c.instructor.full_name },
              ...(c.instructor.department ? [{ label: "Department", value: c.instructor.department }] : []),
              { label: "Students", value: pluralize(c.student_count, "student") },
              { label: "Assignments", value: c.assignment_count },
              {
                label: "Enrollment",
                value: enrolled
                  ? `Enrolled ${c.enrolled_at ? formatDate(c.enrolled_at) : ""}`
                  : !c.enrollment_open
                    ? "Closed"
                    : c.requires_code
                      ? <span className="inline-flex items-center gap-1"><KeyRound size={13} />Code required</span>
                      : "Open",
              },
            ]}
          />
        </Section>
      </div>
      <UnenrollDialog course={leaving ? c : null} onClose={() => setLeaving(false)} onDone={() => { setLeaving(false); if (c.enrollment_open) course.reload(); else navigate("/student/courses", { replace: true }); }} />
    </>
  );
}
