import { Link, useParams } from "react-router-dom";
import { Download, Eye, FileSearch, Mail } from "lucide-react";
import { GradePanel } from "../../components/GradePanel";
import { api, ApiError } from "../../lib/api";
import { duration, formatBytes, formatDateTime } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";
import { Badge } from "../../components/ui/Badge";
import { buttonClass, ButtonLink } from "../../components/ui/Button";
import { ErrorState } from "../../components/ui/Feedback";
import { Avatar, DetailList, FileBadge, PageHeader, Section } from "../../components/ui/Layout";
import { PageLoader } from "../../components/ui/Spinner";
import { SubmissionStatusBadge } from "../../components/ui/StatusBadges";
import { NotFound } from "../NotFound";

export default function SubmissionDetail() {
  const id = Number(useParams().id);
  const sub = useAsync(() => api.teacher.submission(id), [id]);
  const history = useAsync(
    () => (sub.data ? api.teacher.submissions({ assignment_id: sub.data.assignment.id, student_id: sub.data.student.id }) : Promise.resolve([])),
    [sub.data?.id],
  );

  if (sub.loading) return <PageLoader />;
  if (sub.error) {
    if ((sub.error as ApiError).status === 404) return <NotFound inApp />;
    return <ErrorState error={sub.error} onRetry={sub.reload} />;
  }
  const s = sub.data!;
  const deadline = new Date(s.assignment.deadline).getTime();
  const delta = new Date(s.submitted_at).getTime() - deadline;

  return (
    <>
      <PageHeader
        back={{ to: `/teacher/assignments/${s.assignment.id}`, label: s.assignment.title }}
        title={s.assignment.title}
        description={<>Submission by {s.student.full_name}</>}
        actions={
          <>
            <ButtonLink to={`/teacher/submissions/${s.id}/similarity`} icon={<FileSearch size={15} />}>Similarity report</ButtonLink>
            {s.content_type === "application/pdf" && (
              <a href={api.teacher.fileUrl(s.id, true)} target="_blank" rel="noreferrer" className={buttonClass("secondary")}>
                <Eye size={15} /> Preview
              </a>
            )}
            <a href={api.teacher.fileUrl(s.id)} className={buttonClass("primary")}>
              <Download size={15} /> Download file
            </a>
          </>
        }
      />
      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
        <div className="space-y-6">
          <Section title="File">
            <div className="flex items-center gap-3 border-b border-line p-4">
              <FileBadge name={s.file_name} />
              <div className="min-w-0">
                <p className="break-all font-medium">{s.file_name}</p>
                <p className="text-sm text-ink-3">{formatBytes(s.file_size)} · {s.content_type.includes("pdf") ? "PDF document" : "Word document"}</p>
              </div>
            </div>
            <DetailList
              items={[
                { label: "Submitted", value: <span className="tabular">{formatDateTime(s.submitted_at)}</span> },
                { label: "Deadline", value: <span className="tabular">{formatDateTime(s.assignment.deadline)}</span> },
                {
                  label: "Timing",
                  value: delta <= 0 ? <span className="text-ok">On time, {duration(delta)} early</span> : <span className="text-warn">{duration(delta)} after the deadline</span>,
                },
                { label: "Status", value: <SubmissionStatusBadge status={s.status} /> },
                { label: "Attempt", value: <>#{s.attempt} {s.is_latest && <Badge tone="accent" className="ml-1">Latest</Badge>}</> },
                { label: "SHA-256", value: <code className="break-all text-xs text-ink-2">{s.sha256}</code> },
              ]}
            />
          </Section>

          <Section title="All attempts by this student">
            {history.loading ? (
              <p className="p-4 text-sm text-ink-3">Loading…</p>
            ) : (
              <ul className="divide-y divide-line">
                {history.data?.map((h) => (
                  <li key={h.id}>
                    <Link to={`/teacher/submissions/${h.id}`} className={`flex items-center gap-3 px-4 py-2.5 text-sm hover:bg-canvas/70 ${h.id === s.id ? "bg-accent-soft/40" : ""}`}>
                      <span className="tabular w-8 text-ink-3">#{h.attempt}</span>
                      <span className="min-w-0 flex-1 truncate">{h.file_name}</span>
                      <span className="tabular hidden text-ink-3 sm:inline">{formatDateTime(h.submitted_at)}</span>
                      <SubmissionStatusBadge status={h.status} />
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Section>
        </div>
        <aside className="space-y-4">
          <Section title="Grade and feedback">
            <div className="p-4">
              <GradePanel
                assignmentId={s.assignment.id}
                studentId={s.student.id}
                maxMarks={s.assignment.max_marks}
                grade={s.grade}
                hasSubmission
                onSaved={() => sub.reload()}
              />
            </div>
          </Section>
          <Section>
            <div className="flex items-center gap-3 p-4">
              <Avatar name={s.student.full_name} size={40} />
              <div className="min-w-0">
                <p className="truncate font-medium">{s.student.full_name}</p>
                <a href={`mailto:${s.student.email}`} className="flex items-center gap-1 truncate text-sm text-accent hover:underline">
                  <Mail size={13} /> {s.student.email}
                </a>
              </div>
            </div>
            <div className="border-t border-line px-4 py-3">
              <Link to={`/teacher/submissions?student=${s.student.id}&view=all`} className="text-sm text-accent hover:underline">
                All submissions from this student
              </Link>
            </div>
          </Section>
        </aside>
      </div>
    </>
  );
}
