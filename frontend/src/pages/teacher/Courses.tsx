import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ChevronRight, Library, Plus } from "lucide-react";
import { api } from "../../lib/api";
import { formatDate, pluralize } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";
import { CourseFormDialog } from "../../components/CourseFormDialog";
import { Button } from "../../components/ui/Button";
import { EmptyState, ErrorState } from "../../components/ui/Feedback";
import { PageHeader, Section } from "../../components/ui/Layout";
import { Skeleton } from "../../components/ui/Spinner";
import { useToast } from "../../components/ui/Toast";
import { EnrollmentBadge } from "../../components/ui/StatusBadges";

export default function Courses() {
  const { data, error, loading, reload } = useAsync(() => api.teacher.courses());
  const [params, setParams] = useSearchParams();
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  const toast = useToast();

  useEffect(() => {
    if (params.get("new")) {
      setOpen(true);
      setParams({}, { replace: true });
    }
  }, [params, setParams]);

  return (
    <>
      <PageHeader
        title="Courses"
        description="Each course has its own students. Assignments are published to one course."
        actions={<Button variant="primary" icon={<Plus size={15} />} onClick={() => setOpen(true)}>New course</Button>}
      />
      {error ? (
        <ErrorState error={error} onRetry={reload} />
      ) : (
        <Section>
          {loading ? (
            <div className="space-y-3 p-4">{[0, 1].map((i) => <Skeleton key={i} className="h-14" />)}</div>
          ) : !data?.length ? (
            <EmptyState icon={<Library size={18} />} title="No courses yet" action={<Button variant="primary" onClick={() => setOpen(true)}>Create your first course</Button>}>
              Create a course, enroll your students, then publish assignments to it.
            </EmptyState>
          ) : (
            <ul className="divide-y divide-line">
              {data.map((c) => (
                <li key={c.id}>
                  <Link to={`/teacher/courses/${c.id}`} className="group flex items-center gap-4 px-4 py-3.5 hover:bg-canvas/70">
                    <span className="flex h-10 min-w-[64px] items-center justify-center rounded border border-line bg-subtle px-2 text-xs font-semibold text-ink-2">{c.code}</span>
                    <div className="min-w-0 flex-1">
                      <p className="flex min-w-0 items-center gap-2">
                        <span className="truncate font-medium group-hover:text-accent">{c.name}</span>
                        <EnrollmentBadge open={c.enrollment_open} requiresCode={c.requires_code} />
                      </p>
                      <p className="mt-0.5 truncate text-sm text-ink-3">
                        {pluralize(c.student_count, "student")} · {pluralize(c.assignment_count, "assignment")} · created {formatDate(c.created_at)}
                      </p>
                    </div>
                    <ChevronRight size={16} className="shrink-0 text-ink-3" />
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Section>
      )}
      <CourseFormDialog
        open={open}
        onClose={() => setOpen(false)}
        onSaved={(c) => {
          setOpen(false);
          toast("success", `${c.code} created. Now enroll your students.`);
          navigate(`/teacher/courses/${c.id}`);
        }}
      />
    </>
  );
}
