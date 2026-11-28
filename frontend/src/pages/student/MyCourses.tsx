import { useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Compass, Library, LogOut, MoreHorizontal } from "lucide-react";
import type { CatalogCourse } from "../../lib/types";
import { RowMenu } from "../../components/ui/RowMenu";
import { api } from "../../lib/api";
import { formatDate, pluralize } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";
import { CourseCodeTile, UnenrollDialog } from "../../components/CourseEnroll";
import { ButtonLink } from "../../components/ui/Button";
import { EmptyState, ErrorState } from "../../components/ui/Feedback";
import { PageHeader, Section } from "../../components/ui/Layout";
import { Skeleton } from "../../components/ui/Spinner";

export default function MyCourses() {
  const { data, error, loading, reload, setData } = useAsync(() => api.student.myCourses());
  const [leaving, setLeaving] = useState<CatalogCourse | null>(null);
  return (
    <>
      <PageHeader
        title="My courses"
        description="Courses you're enrolled in. Open one to see its assignments."
        actions={<ButtonLink to="/student/courses/explore" variant="primary" icon={<Compass size={15} />}>Explore courses</ButtonLink>}
      />
      {error ? (
        <ErrorState error={error} onRetry={reload} />
      ) : loading && !data ? (
        <div className="grid gap-4 sm:grid-cols-2">{[0, 1].map((i) => <Skeleton key={i} className="h-36" />)}</div>
      ) : !data?.length ? (
        <Section>
          <EmptyState
            icon={<Library size={18} />}
            title="You're not enrolled in any course yet"
            action={<ButtonLink to="/student/courses/explore" variant="primary">Find a course</ButtonLink>}
          >
            Search for your course and enroll. If it needs a code, ask your instructor.
          </EmptyState>
        </Section>
      ) : (
        <ul className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          {data.map((c) => (
            <li key={c.id} className="relative">
              <div className="absolute right-2.5 top-2.5 z-10">
                <RowMenu
                  label={`Options for ${c.name}`}
                  trigger={<MoreHorizontal size={16} />}
                  items={[{ label: "Unenroll", icon: <LogOut size={14} />, danger: true, onSelect: () => setLeaving(c) }]}
                />
              </div>
              <Link to={`/student/courses/${c.id}`} className="panel group flex h-full flex-col p-4 transition-colors hover:border-line-strong">
                <div className="flex items-start gap-3 pr-8">
                  <CourseCodeTile code={c.code} />
                  <div className="min-w-0">
                    <p className="font-medium group-hover:text-accent">{c.name}</p>
                    <p className="mt-0.5 truncate text-sm text-ink-3">{c.instructor.full_name}</p>
                  </div>
                </div>
                <div className="mt-4 flex items-end justify-between gap-3 border-t border-line pt-3 text-sm">
                  <span className="text-ink-2">
                    {c.open_assignments > 0 ? (
                      <span className="font-medium text-ink">{pluralize(c.open_assignments, "assignment")} to do</span>
                    ) : (
                      "Nothing to do right now"
                    )}
                    <span className="block text-xs text-ink-3">{pluralize(c.assignment_count, "assignment")} · enrolled {c.enrolled_at ? formatDate(c.enrolled_at) : ""}</span>
                  </span>
                  <ArrowRight size={16} className="shrink-0 text-ink-3 group-hover:text-accent" />
                </div>
              </Link>
            </li>
          ))}
        </ul>
      )}
      <UnenrollDialog
        course={leaving}
        onClose={() => setLeaving(null)}
        onDone={(c) => { setLeaving(null); setData((list) => list?.filter((x) => x.id !== c.id) ?? list); }}
      />
    </>
  );
}
