import { Link } from "react-router-dom";
import { ArrowRight, CalendarPlus, FilePlus2, Inbox, ListChecks, Users } from "lucide-react";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { dueLabel, firstName, formatDateTime, greeting, pluralize, relativeTime } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";
import { DeadlineRow } from "../../components/DeadlineRow";
import { ButtonLink } from "../../components/ui/Button";
import { EmptyState, ErrorState } from "../../components/ui/Feedback";
import { Avatar, PageHeader, Section, StatStrip } from "../../components/ui/Layout";
import { Skeleton } from "../../components/ui/Spinner";
import { SubmissionStatusBadge } from "../../components/ui/StatusBadges";
import { Badge } from "../../components/ui/Badge";

export default function TeacherDashboard() {
  const { user } = useAuth();
  const { data, error, loading, reload } = useAsync(() => api.teacher.dashboard());
  const today = new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });

  return (
    <>
      <PageHeader
        title={`${greeting()}, ${firstName(user!.full_name)}`}
        description={today}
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
                { label: "Students", value: data.total_students, hint: `Enrolled across ${pluralize(data.course_count, "course")}` },
                { label: "Assignments", value: data.total_assignments, hint: data.draft_count ? `${data.draft_count} still in draft` : `${pluralize(data.upcoming.length, "open deadline")} ahead` },
                { label: "Submissions", value: data.total_submissions, hint: "Including resubmissions" },
                { label: "Needs grading", value: data.needs_grading > 0 ? <Link to="/teacher/assignments" className="text-accent hover:underline">{data.needs_grading}</Link> : 0, hint: "Submitted, grade not released" },
              ]}
            />
          )}

          <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <Section
              title="Recent submissions"
              action={
                <Link to="/teacher/submissions" className="inline-flex items-center gap-1 text-sm text-accent hover:underline">
                  View all <ArrowRight size={14} />
                </Link>
              }
            >
              {loading || !data ? (
                <div className="space-y-3 p-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-10" />)}</div>
              ) : data.recent_submissions.length === 0 ? (
                <EmptyState icon={<Inbox size={18} />} title="No submissions yet">
                  Student uploads for your assignments will appear here as they come in.
                </EmptyState>
              ) : (
                <ul className="divide-y divide-line">
                  {data.recent_submissions.map((s) => (
                    <li key={s.id}>
                      <Link to={`/teacher/submissions/${s.id}`} className="flex items-center gap-3 px-4 py-3 hover:bg-canvas/70">
                        <Avatar name={s.student.full_name} size={30} />
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-sm">
                            <span className="font-medium text-ink">{s.student.full_name}</span>
                            <span className="text-ink-3"> · {s.assignment.title}</span>
                          </p>
                          <p className="mt-0.5 text-xs text-ink-3" title={formatDateTime(s.submitted_at)}>
                            {relativeTime(s.submitted_at)}
                            {s.attempt > 1 && ` · Attempt ${s.attempt}`}
                          </p>
                        </div>
                        {s.grade?.status === "graded" ? <Badge tone="accent">Graded</Badge> : <SubmissionStatusBadge status={s.status} />}
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </Section>

            <div className="space-y-6">
              <Section
                title="Upcoming deadlines"
                action={
                  <Link to="/teacher/assignments" className="inline-flex items-center gap-1 text-sm text-accent hover:underline">
                    Manage <ArrowRight size={14} />
                  </Link>
                }
              >
                {loading || !data ? (
                  <div className="space-y-3 p-4">{[0, 1].map((i) => <Skeleton key={i} className="h-11" />)}</div>
                ) : data.upcoming.length === 0 ? (
                  <EmptyState icon={<CalendarPlus size={18} />} title="No upcoming deadlines" action={<ButtonLink to={data.course_count ? "/teacher/assignments/new" : "/teacher/courses?new=1"} size="sm">{data.course_count ? "Create an assignment" : "Create a course"}</ButtonLink>}>
                    Published assignments with a future deadline will be listed here.
                  </EmptyState>
                ) : (
                  <ul className="divide-y divide-line">
                    {data.upcoming.map((a) => (
                      <DeadlineRow
                        key={a.id}
                        to={`/teacher/assignments/${a.id}`}
                        deadline={a.deadline}
                        title={a.title}
                        meta={`${a.course.code} · ${dueLabel(a.deadline)} · ${a.stats.submitted}/${a.stats.enrolled} submitted`}
                      />
                    ))}
                  </ul>
                )}
              </Section>

              <Section title="Quick actions" bodyClass="grid grid-cols-1 gap-px bg-line sm:grid-cols-3">
                {[
                  { to: "/teacher/assignments/new", icon: <FilePlus2 size={16} />, label: "Create assignment" },
                  { to: "/teacher/assignments", icon: <ListChecks size={16} />, label: "Grade submissions" },
                  { to: "/teacher/courses", icon: <Users size={16} />, label: "Manage courses" },
                ].map((q) => (
                  <Link key={q.to} to={q.to} className="flex items-center gap-2.5 bg-surface px-4 py-3 text-sm font-medium text-ink hover:bg-canvas sm:flex-col sm:items-start sm:gap-2 sm:py-3.5">
                    <span className="text-ink-3">{q.icon}</span>
                    {q.label}
                  </Link>
                ))}
              </Section>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
