import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { BookOpen, ChevronRight, Search } from "lucide-react";
import { api } from "../../lib/api";
import { dueLabel, formatDateTime } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";
import { EmptyState, ErrorState } from "../../components/ui/Feedback";
import { inputClass } from "../../components/ui/Field";
import { PageHeader, Section, Segmented } from "../../components/ui/Layout";
import { Skeleton } from "../../components/ui/Spinner";
import { AssignmentStateBadge, studentState } from "../../components/ui/StatusBadges";
import type { StudentAssignment } from "../../lib/types";

type Filter = "all" | "pending" | "submitted" | "closed";
const match = (a: StudentAssignment, f: Filter) => {
  const s = studentState(a);
  if (f === "pending") return s === "open" || s === "due-soon" || s === "overdue-open";
  if (f === "submitted") return s === "submitted" || s === "late" || s === "graded";
  if (f === "closed") return s === "closed";
  return true;
};

export default function StudentAssignments() {
  const { data, error, loading, reload } = useAsync(() => api.student.assignments());
  const [params, setParams] = useSearchParams();
  const filter = (params.get("filter") as Filter) || "all";
  const [q, setQ] = useState("");

  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const list = (data ?? []).filter((a) => match(a, filter) && (!needle || a.title.toLowerCase().includes(needle)));
    // Open work first (soonest deadline), then past items (most recent first).
    const now = Date.now();
    return list.sort((a, b) => {
      const ap = new Date(a.deadline).getTime() < now, bp = new Date(b.deadline).getTime() < now;
      if (ap !== bp) return ap ? 1 : -1;
      return ap ? +new Date(b.deadline) - +new Date(a.deadline) : +new Date(a.deadline) - +new Date(b.deadline);
    });
  }, [data, filter, q]);

  const counts = useMemo(() => {
    const c = { all: 0, pending: 0, submitted: 0, closed: 0 };
    for (const a of data ?? []) for (const f of ["all", "pending", "submitted", "closed"] as Filter[]) if (match(a, f)) c[f]++;
    return c;
  }, [data]);

  return (
    <>
      <PageHeader title="Assignments" description="Published assignments from your courses, with deadlines in your local time." />
      {error ? (
        <ErrorState error={error} onRetry={reload} />
      ) : (
        <Section>
          <div className="flex flex-col gap-3 border-b border-line p-3 sm:flex-row sm:items-center sm:justify-between">
            <Segmented
              value={filter}
              onChange={(v) => setParams(v === "all" ? {} : { filter: v }, { replace: true })}
              options={[
                { value: "all", label: "All", count: data ? counts.all : undefined },
                { value: "pending", label: "To do", count: data ? counts.pending : undefined },
                { value: "submitted", label: "Submitted", count: data ? counts.submitted : undefined },
                { value: "closed", label: "Missed", count: data ? counts.closed : undefined },
              ]}
            />
            <div className="relative sm:w-64">
              <Search size={15} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-3" />
              <input className={`${inputClass} h-8 pl-8 text-sm`} placeholder="Search by title" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search assignments" />
            </div>
          </div>
          {loading ? (
            <div className="space-y-3 p-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-12" />)}</div>
          ) : rows.length === 0 ? (
            data?.length === 0 ? (
              <EmptyState icon={<BookOpen size={18} />} title="No assignments yet">
                Assignments appear here once a teacher enrolls you in a course and publishes work to it.
              </EmptyState>
            ) : (
              <EmptyState icon={<Search size={18} />} title="No matching assignments">
                Try a different filter or search term.
              </EmptyState>
            )
          ) : (
            <ul className="divide-y divide-line">
              {rows.map((a) => (
                <li key={a.id}>
                  <Link to={`/student/assignments/${a.id}`} className="group flex items-center gap-4 px-4 py-3.5 hover:bg-canvas/70">
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-medium group-hover:text-accent">{a.title}</p>
                      <p className="mt-0.5 truncate text-sm text-ink-3">
                        <span className="font-medium text-ink-2">{a.course.code}</span> · <span title={formatDateTime(a.deadline)}>{dueLabel(a.deadline)}</span>
                        {a.grade?.marks != null && <> · <span className="text-accent-ink">{a.grade.marks}/{a.max_marks}</span></>}
                        <span className="hidden md:inline"> · {formatDateTime(a.deadline)}</span>
                      </p>
                    </div>
                    <AssignmentStateBadge a={a} />
                    <ChevronRight size={16} className="hidden shrink-0 text-ink-3 sm:block" />
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Section>
      )}
    </>
  );
}
