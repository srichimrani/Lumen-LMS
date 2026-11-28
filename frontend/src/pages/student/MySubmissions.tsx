import { useMemo, useState } from "react";
import { FileStack } from "lucide-react";
import { api } from "../../lib/api";
import { useAsync } from "../../lib/useAsync";
import { SubmissionTable } from "../../components/SubmissionTable";
import { ButtonLink } from "../../components/ui/Button";
import { EmptyState, ErrorState } from "../../components/ui/Feedback";
import { PageHeader, Section, Segmented } from "../../components/ui/Layout";
import { Skeleton } from "../../components/ui/Spinner";

export default function MySubmissions() {
  const { data, error, loading, reload } = useAsync(() => api.student.submissions());
  const [view, setView] = useState<"all" | "latest">("all");
  const rows = useMemo(() => (data ?? []).filter((s) => view === "all" || s.is_latest), [data, view]);

  return (
    <>
      <PageHeader title="My submissions" description="Every file you've submitted, newest first." />
      {error ? (
        <ErrorState error={error} onRetry={reload} />
      ) : (
        <Section>
          {loading ? (
            <div className="space-y-3 p-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-12" />)}</div>
          ) : !data?.length ? (
            <EmptyState icon={<FileStack size={18} />} title="No submissions yet" action={<ButtonLink to="/student/assignments?filter=pending" variant="primary">See what's due</ButtonLink>}>
              When you submit an assignment, the file, time and status will appear here.
            </EmptyState>
          ) : (
            <>
              <div className="border-b border-line p-3">
                <Segmented
                  value={view}
                  onChange={setView}
                  options={[
                    { value: "all", label: "All attempts", count: data.length },
                    { value: "latest", label: "Latest per assignment", count: data.filter((s) => s.is_latest).length },
                  ]}
                />
              </div>
              <SubmissionTable rows={rows} fileUrl={api.student.fileUrl} />
            </>
          )}
        </Section>
      )}
    </>
  );
}
