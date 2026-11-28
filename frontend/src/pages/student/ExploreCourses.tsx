import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Compass, Search } from "lucide-react";
import { api } from "../../lib/api";
import { useAsync } from "../../lib/useAsync";
import type { CatalogCourse } from "../../lib/types";
import { CourseCodeTile, CourseFacts, EnrollButton } from "../../components/CourseEnroll";
import { EmptyState, ErrorState } from "../../components/ui/Feedback";
import { inputClass } from "../../components/ui/Field";
import { PageHeader, Section } from "../../components/ui/Layout";
import { Skeleton } from "../../components/ui/Spinner";

export default function ExploreCourses() {
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState(params.get("q") ?? "");
  const [query, setQuery] = useState(q.trim());
  // Search as the student types, without a request per keystroke.
  useEffect(() => {
    const t = setTimeout(() => {
      setQuery(q.trim());
      setParams(q.trim() ? { q: q.trim() } : {}, { replace: true });
    }, 250);
    return () => clearTimeout(t);
  }, [q, setParams]);
  const { data, error, loading, reload, setData } = useAsync(() => api.student.exploreCourses(query), [query]);
  const update = (c: CatalogCourse) => setData((list) => list?.map((x) => (x.id === c.id ? c : x)) ?? list);

  return (
    <>
      <PageHeader title="Explore courses" description="Find a course by name, code or instructor and enroll. Some courses ask for a code from your instructor." />
      <Section>
        <div className="border-b border-line p-3">
          <div className="relative">
            <Search size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-3" />
            <input
              className={`${inputClass} h-10 pl-9`}
              placeholder="Search courses, e.g. Data Structures"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              aria-label="Search courses"
              type="search"
              autoFocus
            />
          </div>
        </div>
        {error ? (
          <ErrorState error={error} onRetry={reload} />
        ) : loading && !data ? (
          <div className="space-y-3 p-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-16" />)}</div>
        ) : !data?.length ? (
          <EmptyState icon={<Compass size={18} />} title={query ? "No courses match your search" : "No courses are open for enrollment"}>
            {query ? "Try a shorter name, the course code, or your instructor's name." : "When an instructor opens a course for enrollment, it will appear here."}
          </EmptyState>
        ) : (
          <ul className="divide-y divide-line">
            {data.map((c) => (
              <li key={c.id} className="flex flex-col gap-3 px-4 py-4 sm:flex-row sm:items-center">
                <Link to={`/student/courses/${c.id}`} className="group flex min-w-0 flex-1 items-start gap-4">
                  <CourseCodeTile code={c.code} />
                  <div className="min-w-0 flex-1">
                    <p className="font-medium group-hover:text-accent">{c.name}</p>
                    <p className="mt-0.5 text-sm text-ink-2">
                      {c.instructor.full_name}
                      {c.instructor.department && <span className="text-ink-3"> · {c.instructor.department}</span>}
                    </p>
                    {c.description && <p className="mt-1 line-clamp-2 text-sm text-ink-3">{c.description}</p>}
                    <p className="mt-1.5"><CourseFacts c={c} /></p>
                  </div>
                </Link>
                <div className="flex shrink-0 items-center gap-2 sm:pl-2">
                  <Link to={`/student/courses/${c.id}`} className="text-sm text-accent hover:underline">Details</Link>
                  <EnrollButton course={c} onEnrolled={update} size="sm" />
                </div>
              </li>
            ))}
          </ul>
        )}
      </Section>
    </>
  );
}
