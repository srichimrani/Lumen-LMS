import { useNavigate, useParams } from "react-router-dom";
import { RefreshCw, Users } from "lucide-react";
import { SimilarityCheckStatus, SimilarityNotice } from "../../components/SimilarityNotice";
import { Button, ButtonLink } from "../../components/ui/Button";
import { EmptyState, ErrorState } from "../../components/ui/Feedback";
import { inputClass } from "../../components/ui/Field";
import { Avatar, PageHeader, Section } from "../../components/ui/Layout";
import { PageLoader } from "../../components/ui/Spinner";
import { SimilarityStatusBadge } from "../../components/ui/StatusBadges";
import { api, ApiError } from "../../lib/api";
import { formatDateTime } from "../../lib/format";
import { formatPercent, otherWorkLabel, useSimilarityCheck } from "../../lib/similarity";
import type { RosterRow, SimilaritySummary } from "../../lib/types";
import { useAsync } from "../../lib/useAsync";
import { NotFound } from "../NotFound";

export default function SimilarityOverview() {
  const { id } = useParams();
  // The key starts the page again for each assignment, so it never shows another one's results.
  return <AssignmentOverview key={id} id={Number(id)} />;
}

function AssignmentOverview({ id }: { id: number }) {
  const navigate = useNavigate();
  const page = useAsync(
    () => Promise.all([api.teacher.assignments(), api.teacher.roster(id), api.teacher.similarity(id)]),
    [id],
  );
  const { checking, error, finished, check } = useSimilarityCheck(page.reload);

  if (page.error) {
    if (page.error instanceof ApiError && page.error.status === 404) return <NotFound inApp />;
    return <ErrorState error={page.error} onRetry={page.reload} />;
  }
  if (!page.data) return <PageLoader label="Loading similarity results" />;

  const [assignments, roster, summaries] = page.data;
  const assignment = assignments.find((a) => a.id === id);
  if (!assignment) return <NotFound inApp />;
  const bySubmission = new Map(summaries.map((s) => [s.submission_id, s]));

  return (
    <>
      <PageHeader
        back={{ to: `/teacher/assignments/${id}`, label: assignment.title }}
        title="Similarity overview"
        description={<>{assignment.course.code} · {assignment.title}</>}
        actions={
          // Don't switch assignments during a check, or its result or error might not be shown.
          <select
            className={`${inputClass} w-full sm:w-72`}
            value={id}
            disabled={checking !== null}
            onChange={(e) => navigate(`/teacher/assignments/${e.target.value}/similarity`)}
            aria-label="Choose an assignment"
          >
            {assignments.map((a) => (
              <option key={a.id} value={a.id}>{a.course.code} · {a.title}</option>
            ))}
          </select>
        }
      />

      <div className="space-y-6">
        <SimilarityNotice />
        <SimilarityCheckStatus checking={checking !== null} error={error} finished={finished} />

        <Section title="Latest attempts">
          {roster.length === 0 ? (
            <EmptyState icon={<Users size={18} />} title="No students yet">
              Students will appear here after they join the course or submit work.
            </EmptyState>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[980px] text-sm">
                <thead>
                  <tr className="border-b border-line text-left text-xs text-ink-3">
                    <th className="px-4 py-2 font-medium">Student</th>
                    <th className="px-4 py-2 font-medium">Status</th>
                    <th className="px-4 py-2 text-right font-medium">Similar</th>
                    <th className="px-4 py-2 text-right font-medium">New</th>
                    <th className="px-4 py-2 text-right font-medium">Sentences</th>
                    <th className="px-4 py-2 font-medium">Other work to compare</th>
                    <th className="px-4 py-2 font-medium">Checked</th>
                    <th className="px-4 py-2"><span className="sr-only">Actions</span></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {roster.map((row) => (
                    <StudentResult
                      key={row.student.id}
                      row={row}
                      // An earlier attempt's result must not be shown for the latest one.
                      summary={row.latest_submission ? bySubmission.get(row.latest_submission.id) : undefined}
                      checking={checking}
                      onCheck={check}
                    />
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Section>
      </div>
    </>
  );
}

function StudentResult({
  row,
  summary,
  checking,
  onCheck,
}: {
  row: RosterRow;
  summary: SimilaritySummary | undefined;
  checking: number | null;
  onCheck: (submissionId: number) => void;
}) {
  const submission = row.latest_submission;
  const ready = summary?.report_status === "ready";
  // With no text, the API returns 0% for both, but that isn't a real result.
  const result = ready && summary.sentence_count > 0 ? summary : undefined;

  return (
    <tr className="hover:bg-canvas/60">
      <td className="px-4 py-2.5">
        <div className="flex items-center gap-2.5">
          <Avatar name={row.student.full_name} size={28} />
          <span className="min-w-0">
            <span className="block truncate font-medium text-ink">{row.student.full_name}</span>
            {submission && <span className="block text-xs text-ink-3">Attempt {submission.attempt}</span>}
          </span>
        </div>
      </td>
      <td className="px-4 py-2.5"><SimilarityStatusBadge hasSubmission={submission !== null} summary={summary} /></td>
      <td className="tabular px-4 py-2.5 text-right">{formatPercent(result?.similar_pct)}</td>
      <td className="tabular px-4 py-2.5 text-right">{formatPercent(result?.new_pct)}</td>
      <td className="tabular px-4 py-2.5 text-right">{summary ? summary.sentence_count : "—"}</td>
      <td className="px-4 py-2.5 text-ink-2">{summary ? otherWorkLabel(summary) : "—"}</td>
      <td className="tabular whitespace-nowrap px-4 py-2.5 text-ink-2">{summary ? formatDateTime(summary.checked_at) : "—"}</td>
      <td className="px-4 py-2.5">
        {submission && (
          <div className="flex justify-end gap-2">
            {ready && (
              <ButtonLink
                to={`/teacher/submissions/${submission.id}/similarity`}
                size="sm"
                aria-label={`Open report: ${row.student.full_name}`}
              >
                Open report
              </ButtonLink>
            )}
            <Button
              size="sm"
              variant={summary ? "secondary" : "primary"}
              icon={<RefreshCw size={14} />}
              loading={checking === submission.id}
              disabled={checking !== null}
              onClick={() => onCheck(submission.id)}
              aria-label={`${summary ? "Check again" : "Check"}: ${row.student.full_name}`}
            >
              {summary ? "Check again" : "Check"}
            </Button>
          </div>
        )}
      </td>
    </tr>
  );
}
