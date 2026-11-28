import { useParams } from "react-router-dom";
import { Award, CalendarClock, FileUp, History, Lock } from "lucide-react";
import { AttachmentList, AttachmentsHeading } from "../../components/Attachments";
import { api } from "../../lib/api";
import { dueLabel, formatDateTime, hoursUntil } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";
import { useConfig } from "../../lib/config";
import { SubmissionTable } from "../../components/SubmissionTable";
import { ButtonLink } from "../../components/ui/Button";
import { Alert, EmptyState, ErrorState } from "../../components/ui/Feedback";
import { DetailList, PageHeader, Section } from "../../components/ui/Layout";
import { PageLoader } from "../../components/ui/Spinner";
import { AssignmentStateBadge } from "../../components/ui/StatusBadges";
import { NotFound } from "../NotFound";

export default function StudentAssignmentDetail() {
  const id = Number(useParams().id);
  const maxAttempts = useConfig().max_attempts;
  const a = useAsync(() => api.student.assignment(id), [id]);
  const subs = useAsync(() => api.student.assignmentSubmissions(id), [id]);

  if (a.loading) return <PageLoader />;
  if (a.error) {
    if ((a.error as { status?: number }).status === 404) return <NotFound inApp />;
    return <ErrorState error={a.error} onRetry={a.reload} />;
  }
  const data = a.data!;
  const past = hoursUntil(data.deadline) < 0;
  const attempts = subs.data?.length ?? 0;

  return (
    <>
      <PageHeader
        back={{ to: "/student/assignments", label: "Assignments" }}
        title={data.title}
        description={<>{data.course.code} · {data.course.name} · {data.teacher.full_name}</>}
        actions={
          data.can_submit ? (
            <ButtonLink to={`/student/assignments/${id}/submit`} variant="primary" icon={<FileUp size={15} />}>
              {data.latest_submission ? "Resubmit" : "Submit assignment"}
            </ButtonLink>
          ) : null
        }
      />

      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,1fr)_300px]">
        <div className="space-y-6">
          {data.grade && (
            <Section title={<span className="flex items-center gap-2"><Award size={15} className="text-accent" />Your grade</span>}>
              <div className="flex flex-col gap-4 p-4 sm:flex-row sm:p-5">
                <div className="shrink-0 sm:w-32">
                  <p className="tabular text-3xl font-semibold">{data.grade.marks}<span className="text-lg font-normal text-ink-3">/{data.max_marks}</span></p>
                  <p className="text-sm text-ink-3">{data.grade.marks !== null && `${Math.round((data.grade.marks / data.max_marks) * 1000) / 10}%`}</p>
                </div>
                <div className="min-w-0 flex-1 border-line sm:border-l sm:pl-5">
                  <p className="text-sm font-medium">Feedback from {data.teacher.full_name}</p>
                  <p className="mt-1 whitespace-pre-wrap text-sm leading-6 text-ink-2">{data.grade.feedback || "No written feedback."}</p>
                  {data.grade.released_at && <p className="mt-2 text-xs text-ink-3">Released {formatDateTime(data.grade.released_at)}</p>}
                </div>
              </div>
            </Section>
          )}
          {!data.course_enrolled && (
            <Alert tone="info" title={`You're no longer enrolled in ${data.course.code}`}>
              Your submissions{data.grade ? ", grade and feedback" : ""} are kept for your records. Enroll in the course again to submit work.
            </Alert>
          )}
          {data.course_enrolled && past && !data.can_submit && !data.grade && (
            <Alert tone={data.latest_submission ? "info" : "warning"} title="Submissions are closed">
              The deadline passed on {formatDateTime(data.deadline)}.
              {!data.latest_submission && " You did not submit this assignment."}
            </Alert>
          )}
          {past && data.can_submit && (
            <Alert tone="warning" title="Past the deadline">
              Your teacher still accepts late submissions for this assignment. They'll be marked as late.
            </Alert>
          )}
          <Section title="Instructions">
            <div className="space-y-4 p-4 sm:p-5">
              <p className="text-md leading-7 text-ink">{data.description}</p>
              {data.instructions && <div className="whitespace-pre-wrap border-t border-line pt-4 text-base leading-7 text-ink-2">{data.instructions}</div>}
            </div>
          </Section>
          {data.attachments.length > 0 && (
            <Section title={<AttachmentsHeading count={data.attachments.length} />}>
              <AttachmentList items={data.attachments} url={(aid, inline) => api.student.attachmentUrl(id, aid, inline)} />
            </Section>
          )}

          <Section title={<span className="flex items-center gap-2"><History size={15} className="text-ink-3" />Your submissions</span>}>
            {subs.loading ? (
              <p className="p-4 text-sm text-ink-3">Loading…</p>
            ) : subs.error ? (
              <p className="p-4 text-sm text-danger">{subs.error.message}</p>
            ) : attempts === 0 ? (
              <EmptyState icon={data.can_submit ? <FileUp size={18} /> : <Lock size={18} />} title="You haven't submitted yet">
                {data.can_submit ? `Upload a ${data.allowed_file_types.map((t) => t.toUpperCase()).join(" or ")} file before the deadline.` : "This assignment no longer accepts submissions."}
              </EmptyState>
            ) : (
              <SubmissionTable rows={subs.data!} showAssignment={false} fileUrl={api.student.fileUrl} />
            )}
          </Section>
        </div>

        <aside className="space-y-4">
          <Section>
            <div className="flex items-center gap-3 border-b border-line p-4">
              <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-subtle text-ink-2">
                <CalendarClock size={17} />
              </span>
              <div>
                <p className="text-sm font-medium">{formatDateTime(data.deadline)}</p>
                <p className="text-xs text-ink-3">{dueLabel(data.deadline)}</p>
              </div>
            </div>
            <DetailList
              items={[
                { label: "Status", value: <AssignmentStateBadge a={data} /> },
                { label: "Maximum marks", value: data.max_marks },
                { label: "Late submissions", value: data.allow_late_submissions ? "Accepted" : "Not accepted" },
                { label: "Attempts", value: <span className="tabular">{attempts} of {maxAttempts}</span> },
                { label: "Accepted files", value: data.allowed_file_types.map((t) => t.toUpperCase()).join(", ") },
              ]}
            />
          </Section>
          <p className="px-1 text-xs leading-5 text-ink-3">
            You can resubmit until the deadline or until your work is graded. Your teacher sees every attempt, and the latest one counts.
          </p>
        </aside>
      </div>
    </>
  );
}
