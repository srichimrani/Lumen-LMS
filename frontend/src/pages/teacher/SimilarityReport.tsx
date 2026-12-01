import { Link, useParams } from "react-router-dom";
import { FileSearch, RefreshCw } from "lucide-react";
import { SimilarityCheckStatus, SimilarityNotice } from "../../components/SimilarityNotice";
import { Button, ButtonLink } from "../../components/ui/Button";
import { Alert, EmptyState, ErrorState } from "../../components/ui/Feedback";
import { PageHeader, Section, StatStrip } from "../../components/ui/Layout";
import { PageLoader } from "../../components/ui/Spinner";
import { SimilarityLabelBadge } from "../../components/ui/StatusBadges";
import { api, ApiError } from "../../lib/api";
import { cn } from "../../lib/cn";
import { formatDateTime, pluralize } from "../../lib/format";
import {
  assignmentName,
  formatPercent,
  formatScore,
  otherWorkLabel,
  parseSource,
  studentName,
  useSimilarityCheck,
} from "../../lib/similarity";
import type {
  SimilarityLabel,
  SimilarityReport as Report,
  SimilaritySentence,
  StudentRow,
  TeacherAssignment,
} from "../../lib/types";
import { useAsync } from "../../lib/useAsync";
import { NotFound } from "../NotFound";

/** Names for the IDs in the report. */
interface Names {
  students: StudentRow[];
  assignments: TeacherAssignment[];
}

/** Wording, colour and score type for each label. The label is always shown as text too. */
const LABELS: Record<SimilarityLabel, { meaning: string; matched: string; score: string; colour: string }> = {
  Exact: {
    meaning: "Very similar wording. One changed word can still change the meaning.",
    matched: "Matched with",
    score: "Wording score",
    colour: "border-l-danger bg-danger-soft/50",
  },
  Paraphrase: {
    meaning: "Similar meaning, but less similar wording.",
    matched: "Similar to",
    score: "Meaning score",
    colour: "border-l-yellow-500 bg-yellow-50",
  },
  Original: {
    meaning: "Neither threshold was reached. This doesn't show that the sentence is original.",
    matched: "",
    score: "Highest meaning score",
    colour: "border-l-ok bg-ok-soft/50",
  },
};

/** Returns the report, or why there isn't one. Other errors are passed on. */
async function loadReport(id: number): Promise<{ report: Report } | { report: null; checked: boolean; reason: string }> {
  try {
    return { report: await api.teacher.similarityReport(id) };
  } catch (e) {
    // 404: not checked yet. 409: the check has no report, or the saved report is damaged.
    if (e instanceof ApiError && (e.status === 404 || e.status === 409)) {
      return { report: null, checked: e.status === 409, reason: e.message };
    }
    throw e;
  }
}

async function loadPage(id: number) {
  // Load this first. The report API also returns 404 for a submission that doesn't exist.
  const submission = await api.teacher.submission(id);
  const [result, summaries, students, assignments] = await Promise.all([
    loadReport(id),
    api.teacher.similarity(submission.assignment.id), // has the check date, which the report doesn't
    api.teacher.students(),
    api.teacher.assignments(),
  ]);
  return { submission, result, summary: summaries.find((s) => s.submission_id === id), names: { students, assignments } };
}

export default function SimilarityReport() {
  const { id } = useParams();
  // The key starts the page again for each submission, so it never shows another student's report.
  return <SubmissionReport key={id} id={Number(id)} />;
}

function SubmissionReport({ id }: { id: number }) {
  const page = useAsync(() => loadPage(id), [id]);
  const { checking, error, finished, check } = useSimilarityCheck(page.reload);

  if (page.error) {
    if (page.error instanceof ApiError && page.error.status === 404) return <NotFound inApp />;
    return <ErrorState error={page.error} onRetry={page.reload} />;
  }
  if (!page.data) return <PageLoader label="Loading similarity report" />;

  const { submission, result, summary, names } = page.data;
  const checked = result.report !== null || result.checked;

  return (
    <>
      <PageHeader
        back={{ to: `/teacher/assignments/${submission.assignment.id}/similarity`, label: "Similarity overview" }}
        title="Similarity report"
        description={<>{submission.student.full_name} · {submission.assignment.title} · Attempt {submission.attempt}</>}
        actions={
          <>
            <ButtonLink to={`/teacher/submissions/${id}`}>View submission</ButtonLink>
            <Button
              variant={checked ? "secondary" : "primary"}
              icon={<RefreshCw size={15} />}
              loading={checking !== null}
              onClick={() => check(id)}
            >
              {checked ? "Check again" : "Check"}
            </Button>
          </>
        }
      />

      <div className="space-y-6">
        <SimilarityNotice />
        <SimilarityCheckStatus checking={checking !== null} error={error} finished={finished} />
        {summary && <p className="text-sm text-ink-3">Last checked: {formatDateTime(summary.checked_at)}</p>}

        {result.report === null ? (
          <Section>
            <EmptyState icon={<FileSearch size={18} />} title={result.checked ? "Report not available" : "Not checked yet"}>
              {result.reason}
            </EmptyState>
          </Section>
        ) : result.report.sentences.length === 0 ? (
          <Section>
            <EmptyState icon={<FileSearch size={18} />} title="No text to compare">
              No sentences were left after removing text such as the question, references and short sentences. This
              doesn't show whether the work is original.
            </EmptyState>
          </Section>
        ) : (
          <>
            {summary?.has_comparisons === false && (
              <Alert tone="warning" title="No other work to compare with">
                No usable text from other students was available, so 0% similar doesn't show that this work is original.
              </Alert>
            )}
            <StatStrip
              items={[
                { label: "Similar", value: formatPercent(result.report.similar_pct), hint: "Exact and Paraphrase" },
                { label: "New", value: formatPercent(result.report.new_pct), hint: "Original" },
                { label: "Sentences", value: result.report.sentences.length },
                { label: "Other work to compare", value: otherWorkLabel(summary), hint: "Some files may not be included" },
              ]}
            />
            <Sources report={result.report} names={names} />
            <Sentences sentences={result.report.sentences} names={names} />
          </>
        )}
      </div>
    </>
  );
}

/** Names the source. Links to the student's submissions for that assignment if both IDs are known. */
function Source({ student, assignment, names }: { student: string; assignment: string | null | undefined; names: Names }) {
  const text = `${studentName(names.students, student)} · ${assignmentName(names.assignments, assignment)}`;
  if (!assignment) return <span>{text}</span>;
  const query = new URLSearchParams({ assignment, student });
  return <Link to={`/teacher/submissions?${query}`} className="text-accent hover:underline">{text}</Link>;
}

function Sources({ report, names }: { report: Report; names: Names }) {
  return (
    <Section title="Similar work by source">
      {report.by_source.length === 0 ? (
        <p className="p-4 text-sm text-ink-3">No matching sources were found.</p>
      ) : (
        <>
          <ul className="divide-y divide-line">
            {report.by_source.map((source) => (
              <li
                key={`${source.student}:${source.assignment_id ?? ""}`}
                className="flex items-start justify-between gap-4 px-4 py-2.5 text-sm"
              >
                <span className="min-w-0 break-words">
                  <Source student={source.student} assignment={source.assignment_id} names={names} />
                </span>
                <span className="tabular shrink-0 text-right">
                  <span className="font-medium">{formatPercent(source.percent)}</span>
                  {source.sentences != null && (
                    <span className="block text-xs text-ink-3">{pluralize(source.sentences, "sentence")}</span>
                  )}
                </span>
              </li>
            ))}
          </ul>
          <p className="border-t border-line px-4 py-3 text-xs text-ink-3">
            Each similar sentence only counts towards its strongest match. Because of rounding, these percentages may not
            add up exactly. Links open the student's submissions, which may have changed since this check.
          </p>
        </>
      )}
    </Section>
  );
}

function Sentences({ sentences, names }: { sentences: SimilaritySentence[]; names: Names }) {
  return (
    <Section title="Sentences">
      <div className="space-y-2 border-b border-line p-4 text-sm text-ink-2">
        {(Object.keys(LABELS) as SimilarityLabel[]).map((label) => (
          <p key={label} className="flex flex-wrap items-center gap-2">
            <SimilarityLabelBadge label={label} /> {LABELS[label].meaning}
          </p>
        ))}
        <p className="text-xs text-ink-3">
          Wording and meaning scores go from 0 to 1, but they measure different things, so don't compare them.
        </p>
      </div>
      <ol className="space-y-3 p-4">
        {sentences.map((sentence, index) => (
          <SentenceResult key={index} sentence={sentence} names={names} />
        ))}
      </ol>
    </Section>
  );
}

function SentenceResult({ sentence, names }: { sentence: SimilaritySentence; names: Names }) {
  const style = LABELS[sentence.label];
  const source = sentence.source === null ? null : parseSource(sentence.source);
  return (
    <li className={cn("rounded border border-l-4 border-line p-3", style.colour)}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <SimilarityLabelBadge label={sentence.label} />
        <span className="tabular text-xs text-ink-2">{style.score}: {formatScore(sentence.score)}</span>
      </div>
      <p className="mt-2 break-words text-base text-ink">{sentence.text}</p>
      <p className="mt-2 break-words text-sm text-ink-2">
        {source ? (
          <>
            {style.matched} <Source student={source.student} assignment={source.assignment} names={names} />
          </>
        ) : (
          "No matching source found"
        )}
      </p>
    </li>
  );
}
