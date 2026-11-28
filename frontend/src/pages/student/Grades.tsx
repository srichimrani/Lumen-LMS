import { Link } from "react-router-dom";
import { Award } from "lucide-react";
import { api } from "../../lib/api";
import { formatDate } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";
import { EmptyState, ErrorState } from "../../components/ui/Feedback";
import { PageHeader, Section, StatStrip } from "../../components/ui/Layout";
import { Progress } from "../../components/ui/Progress";
import { Skeleton } from "../../components/ui/Spinner";

const pct = (m: number | null, max: number) => (m === null ? null : Math.round((m / max) * 1000) / 10);

export default function StudentGrades() {
  const { data, error, loading, reload } = useAsync(() => api.student.grades());
  const scored = (data ?? []).filter((g) => g.marks !== null);
  const avg = scored.length ? Math.round((scored.reduce((s, g) => s + (g.marks! / g.max_marks) * 100, 0) / scored.length) * 10) / 10 : null;

  return (
    <>
      <PageHeader title="Grades" description="Marks and feedback your teachers have released." />
      {error ? (
        <ErrorState error={error} onRetry={reload} />
      ) : loading ? (
        <Skeleton className="h-40" />
      ) : !data?.length ? (
        <Section>
          <EmptyState icon={<Award size={18} />} title="No grades yet" action={<Link to="/student/assignments" className="text-sm font-medium text-accent hover:underline">View assignments</Link>}>
            When a teacher grades your work and releases the result, the marks and feedback appear here.
          </EmptyState>
        </Section>
      ) : (
        <div className="space-y-6">
          <StatStrip
            items={[
              { label: "Graded assignments", value: data.length },
              { label: "Average", value: avg !== null ? `${avg}%` : "—", hint: "Across released grades" },
              { label: "Latest", value: data[0].marks !== null ? `${data[0].marks}/${data[0].max_marks}` : "—", hint: data[0].title },
            ]}
          />
          <Section>
            <ul className="divide-y divide-line">
              {data.map((g) => {
                const p = pct(g.marks, g.max_marks);
                return (
                  <li key={g.assignment_id} className="px-4 py-4 sm:px-5">
                    <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                      <div className="min-w-0">
                        <Link to={`/student/assignments/${g.assignment_id}`} className="font-medium hover:text-accent">{g.title}</Link>
                        <p className="mt-0.5 text-sm text-ink-3">{g.course.code} · {g.course.name}{g.released_at && ` · released ${formatDate(g.released_at)}`}</p>
                      </div>
                      <div className="shrink-0 sm:w-40 sm:text-right">
                        <p className="tabular text-lg font-semibold">{g.marks ?? "—"}<span className="text-sm font-normal text-ink-3">/{g.max_marks}</span></p>
                        {p !== null && <Progress value={p} max={100} className="mt-1" />}
                      </div>
                    </div>
                    {g.feedback && (
                      <blockquote className="mt-3 whitespace-pre-wrap rounded-lg border border-line bg-canvas px-3.5 py-2.5 text-sm leading-6 text-ink-2">{g.feedback}</blockquote>
                    )}
                  </li>
                );
              })}
            </ul>
          </Section>
        </div>
      )}
    </>
  );
}
