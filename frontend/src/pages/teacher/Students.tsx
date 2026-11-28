import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Search, Users } from "lucide-react";
import { api } from "../../lib/api";
import { formatDate, relativeTime } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";
import { EmptyState, ErrorState } from "../../components/ui/Feedback";
import { inputClass } from "../../components/ui/Field";
import { Avatar, PageHeader, Section } from "../../components/ui/Layout";
import { Skeleton } from "../../components/ui/Spinner";
import { Badge } from "../../components/ui/Badge";

export default function Students() {
  const { data, error, loading, reload } = useAsync(() => api.teacher.students());
  const [q, setQ] = useState("");
  const rows = useMemo(() => {
    const n = q.trim().toLowerCase();
    return (data ?? []).filter((s) => !n || s.full_name.toLowerCase().includes(n) || s.email.includes(n));
  }, [data, q]);

  return (
    <>
      <PageHeader title="Students" description={data ? `${data.length} ${data.length === 1 ? "student" : "students"} in your classes. Open a student to see their progress or add them to another course.` : "Students enrolled in your courses."} />
      {error ? (
        <ErrorState error={error} onRetry={reload} />
      ) : (
        <Section>
          <div className="border-b border-line p-3">
            <div className="relative sm:w-72">
              <Search size={15} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-3" />
              <input className={`${inputClass} h-8 pl-8 text-sm`} placeholder="Search by name or email" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search students" />
            </div>
          </div>
          {loading ? (
            <div className="space-y-3 p-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-11" />)}</div>
          ) : !data?.length ? (
            <EmptyState icon={<Users size={18} />} title="No students yet">
              Students appear here once you add them to one of your courses by email, from the course page.
            </EmptyState>
          ) : rows.length === 0 ? (
            <EmptyState icon={<Search size={18} />} title="No matching students">Try a different name or email.</EmptyState>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[720px] text-sm">
                <thead>
                  <tr className="border-b border-line text-left text-xs text-ink-3">
                    <th className="px-4 py-2 font-medium">Name</th>
                    <th className="px-4 py-2 font-medium">Your courses</th>
                    <th className="px-4 py-2 font-medium">Joined</th>
                    <th className="px-4 py-2 text-right font-medium">Submissions</th>
                    <th className="px-4 py-2 font-medium">Last submission</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {rows.map((s) => (
                    <tr key={s.id} className="hover:bg-canvas/60">
                      <td className="px-4 py-2.5">
                        <div className="flex items-center gap-2.5">
                          <Avatar name={s.full_name} size={30} />
                          <Link to={`/teacher/students/${s.id}`} className="min-w-0">
                            <p className="truncate font-medium hover:text-accent">{s.full_name}</p>
                            <p className="truncate text-xs text-ink-3">{s.email}</p>
                          </Link>
                        </div>
                      </td>
                      <td className="px-4 py-2.5">
                        {s.courses.length ? (
                          <span className="flex flex-wrap gap-1">{s.courses.map((c) => <Badge key={c.id} tone="neutral">{c.code}</Badge>)}</span>
                        ) : <span className="text-xs text-ink-3">Not enrolled</span>}
                      </td>
                      <td className="tabular whitespace-nowrap px-4 py-2.5 text-ink-2">{formatDate(s.created_at)}</td>
                      <td className="tabular px-4 py-2.5 text-right">
                        {s.submission_count > 0 ? (
                          <Link to={`/teacher/submissions?student=${s.id}&view=all`} className="text-accent hover:underline">{s.submission_count}</Link>
                        ) : (
                          <span className="text-ink-3">0</span>
                        )}
                      </td>
                      <td className="whitespace-nowrap px-4 py-2.5 text-ink-2">
                        {s.last_submission_at ? relativeTime(s.last_submission_at) : <span className="text-ink-3">None</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Section>
      )}
    </>
  );
}
