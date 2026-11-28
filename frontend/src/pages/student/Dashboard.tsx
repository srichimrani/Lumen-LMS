import { Link } from "react-router-dom";
import { ArrowRight, Award, CalendarCheck2, Compass, FileUp, Inbox, Library, LogOut, MoreHorizontal } from "lucide-react";
import { CourseCodeTile, UnenrollDialog } from "../../components/CourseEnroll";
import { RowMenu } from "../../components/ui/RowMenu";
import type { CatalogCourse } from "../../lib/types";
import { useState } from "react";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { dueLabel, firstName, formatDateTime, greeting, pluralize, relativeTime } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";
import { DeadlineRow } from "../../components/DeadlineRow";
import { EmptyState, ErrorState } from "../../components/ui/Feedback";
import { FileBadge, PageHeader, Section, StatStrip } from "../../components/ui/Layout";
import { Skeleton } from "../../components/ui/Spinner";
import { AssignmentStateBadge, SubmissionStatusBadge } from "../../components/ui/StatusBadges";

export default function StudentDashboard() {
  const { user } = useAuth();
  const { data, error, loading, reload } = useAsync(() => api.student.dashboard());
  const courses = useAsync(() => api.student.myCourses());
  const [leaving, setLeaving] = useState<CatalogCourse | null>(null);
  const today = new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });

  const dueThisWeek = data?.upcoming.filter(
    (a) => !a.latest_submission && new Date(a.deadline).getTime() - Date.now() < 7 * 86400_000,
  ).length;

  return (
    <>
      <PageHeader
        title={`${greeting()}, ${firstName(user!.full_name)}`}
        description={
          <>
            {today}
            {data && dueThisWeek ? <> · <span className="text-ink">{pluralize(dueThisWeek, "assignment")} due this week</span></> : null}
          </>
        }
      />

      {error ? (
        <ErrorState error={error} onRetry={reload} />
      ) : (
        <div className="space-y-6">
          {loading || !data ? (
            <Skeleton className="h-[86px] w-full" />
          ) : (
            <StatStrip
              items={[
                { label: "Available assignments", value: data.total_assignments },
                { label: "Pending", value: data.pending, hint: "Not yet submitted" },
                { label: "Submitted", value: data.submitted },
                { label: "Missed", value: data.overdue, hint: "Past deadline, no submission" },
              ]}
            />
          )}

          <Section
            title={<span className="flex items-center gap-2"><Library size={15} className="text-accent" />My courses</span>}
            action={
              <Link to="/student/courses/explore" className="inline-flex items-center gap-1 text-sm text-accent hover:underline">
                <Compass size={14} /> Explore courses
              </Link>
            }
          >
            {courses.loading && !courses.data ? (
              <div className="p-4"><Skeleton className="h-12" /></div>
            ) : !courses.data?.length ? (
              <EmptyState icon={<Compass size={18} />} title="You're not enrolled in any course yet" action={<Link to="/student/courses/explore" className="text-sm font-medium text-accent hover:underline">Find your course</Link>}>
                Search for your course and enroll. Its assignments will then appear here.
              </EmptyState>
            ) : (
              <ul className="grid grid-cols-1 divide-y divide-line sm:grid-cols-2 sm:divide-y-0">
                {courses.data.map((c) => (
                  <li key={c.id} className="flex items-center pr-2 hover:bg-canvas/70 sm:border-b sm:border-line sm:odd:border-r">
                    <Link to={`/student/courses/${c.id}`} className="group flex min-w-0 flex-1 items-center gap-3 px-4 py-3">
                      <CourseCodeTile code={c.code} />
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-medium group-hover:text-accent">{c.name}</p>
                        <p className="truncate text-xs text-ink-3">
                          {c.instructor.full_name} · {c.open_assignments ? `${pluralize(c.open_assignments, "assignment")} to do` : "nothing to do"}
                        </p>
                      </div>
                    </Link>
                    <RowMenu
                      label={`Options for ${c.name}`}
                      trigger={<MoreHorizontal size={16} />}
                      items={[{ label: "Unenroll", icon: <LogOut size={14} />, danger: true, onSelect: () => setLeaving(c) }]}
                    />
                  </li>
                ))}
              </ul>
            )}
          </Section>
          <UnenrollDialog
            course={leaving}
            onClose={() => setLeaving(null)}
            onDone={() => { setLeaving(null); courses.reload(); reload(); }}
          />

          <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
            <Section
              title="Upcoming deadlines"
              action={
                <Link to="/student/assignments" className="inline-flex items-center gap-1 text-sm text-accent hover:underline">
                  All assignments <ArrowRight size={14} />
                </Link>
              }
            >
              {loading || !data ? (
                <div className="space-y-3 p-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-11" />)}</div>
              ) : data.upcoming.length === 0 ? (
                <EmptyState icon={<CalendarCheck2 size={18} />} title="Nothing due right now">
                  When your teacher publishes a new assignment, its deadline will show up here.
                </EmptyState>
              ) : (
                <ul className="divide-y divide-line">
                  {data.upcoming.map((a) => (
                    <DeadlineRow
                      key={a.id}
                      to={`/student/assignments/${a.id}`}
                      deadline={a.deadline}
                      title={a.title}
                      meta={`${a.course.code} · ${dueLabel(a.deadline)}`}
                      right={<AssignmentStateBadge a={a} />}
                    />
                  ))}
                </ul>
              )}
            </Section>

            <Section title="Recent activity">
              {loading || !data ? (
                <div className="space-y-3 p-4">{[0, 1].map((i) => <Skeleton key={i} className="h-10" />)}</div>
              ) : data.recent_submissions.length === 0 ? (
                <EmptyState icon={<Inbox size={18} />} title="No submissions yet">
                  Files you submit will be listed here with their time and status.
                </EmptyState>
              ) : (
                <ul className="divide-y divide-line">
                  {data.recent_submissions.map((s) => (
                    <li key={s.id} className="flex gap-3 px-4 py-3">
                      <FileBadge name={s.file_name} />
                      <div className="min-w-0 flex-1">
                        <p className="text-sm">
                          <span className="text-ink-2">Submitted to </span>
                          <Link to={`/student/assignments/${s.assignment.id}`} className="font-medium text-ink hover:text-accent">
                            {s.assignment.title}
                          </Link>
                        </p>
                        <p className="mt-0.5 flex items-center gap-2 text-xs text-ink-3" title={formatDateTime(s.submitted_at)}>
                          {relativeTime(s.submitted_at)} · Attempt {s.attempt}
                          {s.status === "late" && <SubmissionStatusBadge status={s.status} />}
                        </p>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </Section>
          </div>

          {data && data.recent_grades.length > 0 && (
            <Section
              title={<span className="flex items-center gap-2"><Award size={15} className="text-accent" />Recent grades</span>}
              action={<Link to="/student/grades" className="inline-flex items-center gap-1 text-sm text-accent hover:underline">All grades <ArrowRight size={14} /></Link>}
            >
              <ul className="divide-y divide-line">
                {data.recent_grades.map((g) => (
                  <li key={g.assignment_id}>
                    <Link to={`/student/assignments/${g.assignment_id}`} className="flex items-start gap-4 px-4 py-3 hover:bg-canvas/70">
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-medium">{g.title}</p>
                        <p className="mt-0.5 truncate text-sm text-ink-3">{g.feedback ?? "No written feedback."}</p>
                      </div>
                      <span className="tabular shrink-0 font-semibold">{g.marks}<span className="text-sm font-normal text-ink-3">/{g.max_marks}</span></span>
                    </Link>
                  </li>
                ))}
              </ul>
            </Section>
          )}

          {data && data.pending > 0 && (
            <div className="flex flex-col gap-3 rounded-lg border border-dashed border-line-strong px-4 py-3.5 sm:flex-row sm:items-center sm:justify-between">
              <p className="flex items-center gap-2.5 text-sm text-ink-2">
                <FileUp size={16} className="text-ink-3" />
                You have {pluralize(data.pending, "assignment")} waiting for a submission.
              </p>
              <Link to="/student/assignments?filter=pending" className="text-sm font-medium text-accent hover:underline">
                View pending
              </Link>
            </div>
          )}
        </div>
      )}
    </>
  );
}
