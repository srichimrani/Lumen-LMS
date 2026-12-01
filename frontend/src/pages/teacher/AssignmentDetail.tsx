import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { CalendarClock, Download, Eye, EyeOff, FileSearch, Pencil, Search, Send, Trash2, Users } from "lucide-react";
import { api, ApiError } from "../../lib/api";
import { dueLabel, formatDateTime, pluralize, relativeTime } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";
import type { RosterRow, WorkState } from "../../lib/types";
import { AttachmentList, AttachmentsHeading } from "../../components/Attachments";
import { GradePanel, gradeLabel } from "../../components/GradePanel";
import { Button, ButtonLink } from "../../components/ui/Button";
import { ConfirmDialog, Dialog } from "../../components/ui/Dialog";
import { EmptyState, ErrorState } from "../../components/ui/Feedback";
import { inputClass } from "../../components/ui/Field";
import { Avatar, DetailList, PageHeader, Section, Segmented, StatStrip } from "../../components/ui/Layout";
import { Progress } from "../../components/ui/Progress";
import { PageLoader, Skeleton } from "../../components/ui/Spinner";
import { PublishBadge, WorkStateBadge } from "../../components/ui/StatusBadges";
import { useToast } from "../../components/ui/Toast";
import { NotFound } from "../NotFound";

type Filter = "all" | "needs" | "graded" | "missing" | "late";
const needsGrading = (r: RosterRow) => !!r.latest_submission && r.state !== "graded";
const match = (r: RosterRow, f: Filter) =>
  f === "all" || (f === "needs" && needsGrading(r)) || (f === "graded" && r.state === "graded") || (f === "missing" && (r.state === "missing" || r.state === "pending")) || (f === "late" && !!r.latest_submission && r.latest_submission.status === "late");

export default function TeacherAssignmentDetail() {
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const toast = useToast();
  const a = useAsync(() => api.teacher.assignment(id), [id]);
  const roster = useAsync(() => api.teacher.roster(id), [id]);
  const [filter, setFilter] = useState<Filter>("all");
  const [q, setQ] = useState("");
  const [grading, setGrading] = useState<RosterRow | null>(null);
  const [toggling, setToggling] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const rows = useMemo(() => {
    const n = q.trim().toLowerCase();
    return (roster.data ?? []).filter((r) => match(r, filter) && (!n || r.student.full_name.toLowerCase().includes(n) || r.student.email.includes(n)));
  }, [roster.data, filter, q]);

  if (a.loading && !a.data) return <PageLoader />;
  if (a.error) return (a.error as ApiError).status === 404 ? <NotFound inApp /> : <ErrorState error={a.error} onRetry={a.reload} />;
  const data = a.data!;
  const s = data.stats;
  const count = (f: Filter) => (roster.data ?? []).filter((r) => match(r, f)).length;

  const togglePublish = async () => {
    setToggling(true);
    try {
      const upd = data.is_published ? await api.teacher.unpublish(id) : await api.teacher.publish(id);
      a.setData(upd);
      toast("success", upd.is_published ? `Published. Students in ${upd.course.code} can see it now.` : "Unpublished. Students can no longer see this assignment.");
    } catch (e) {
      toast("error", e instanceof ApiError ? e.message : "Could not update the assignment.");
    } finally {
      setToggling(false);
    }
  };

  const doDelete = async () => {
    setDeleting(true);
    try {
      await api.teacher.deleteAssignment(id);
      toast("success", `"${data.title}" was deleted.`);
      navigate("/teacher/assignments", { replace: true });
    } catch (e) {
      toast("error", e instanceof ApiError ? e.message : "Could not delete the assignment.");
      setDeleting(false);
    }
  };

  return (
    <>
      <PageHeader
        back={{ to: "/teacher/assignments", label: "Assignments" }}
        title={<span className="flex flex-wrap items-center gap-2.5">{data.title} <PublishBadge published={data.is_published} /></span>}
        description={<><Link to={`/teacher/courses/${data.course.id}`} className="hover:text-accent">{data.course.code} · {data.course.name}</Link> · due {formatDateTime(data.deadline)}</>}
        actions={
          <>
            <ButtonLink to={`/teacher/assignments/${id}/similarity`} icon={<FileSearch size={14} />}>Similarity</ButtonLink>
            <ButtonLink to={`/teacher/assignments/${id}/edit`} icon={<Pencil size={14} />}>Edit</ButtonLink>
            <Button variant={data.is_published ? "secondary" : "primary"} icon={data.is_published ? <EyeOff size={14} /> : <Send size={14} />} onClick={togglePublish} loading={toggling}>
              {data.is_published ? "Unpublish" : "Publish"}
            </Button>
          </>
        }
      />

      <div className="space-y-6">
        {!data.is_published && (
          <div className="flex flex-col gap-2 rounded-lg border border-dashed border-line-strong bg-surface px-4 py-3 text-sm text-ink-2 sm:flex-row sm:items-center sm:justify-between">
            <span>This assignment is a <span className="font-medium text-ink">draft</span>. Students can't see it or submit until you publish it.</span>
          </div>
        )}
        <StatStrip
          items={[
            { label: "Submitted", value: <>{s.submitted}<span className="text-base font-normal text-ink-3">/{s.enrolled}</span></>, hint: <Progress value={s.submitted} max={s.enrolled} className="mt-1.5" /> },
            { label: "Needs grading", value: s.needs_grading, hint: s.late ? `${s.late} submitted late` : "Submitted, not yet released" },
            { label: "Missing", value: s.missing, hint: "Past deadline, nothing submitted" },
            { label: "Graded", value: s.graded, hint: s.average_marks !== null ? `Average ${s.average_marks}/${data.max_marks}` : `Out of ${data.max_marks} marks` },
          ]}
        />

        <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,1fr)_300px]">
          <Section>
            <div className="flex flex-col gap-3 border-b border-line p-3 xl:flex-row xl:items-center xl:justify-between">
              <Segmented
                value={filter}
                onChange={setFilter}
                options={[
                  { value: "all", label: "All students", count: roster.data ? count("all") : undefined },
                  { value: "needs", label: "Needs grading", count: roster.data ? count("needs") : undefined },
                  { value: "graded", label: "Graded", count: roster.data ? count("graded") : undefined },
                  { value: "missing", label: "Not submitted", count: roster.data ? count("missing") : undefined },
                  { value: "late", label: "Late", count: roster.data ? count("late") : undefined },
                ]}
              />
              <div className="relative xl:w-52">
                <Search size={15} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-3" />
                <input className={`${inputClass} h-8 pl-8 text-sm`} placeholder="Search students" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search students" />
              </div>
            </div>
            {roster.loading && !roster.data ? (
              <div className="space-y-3 p-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-11" />)}</div>
            ) : roster.error ? (
              <p className="p-4 text-sm text-danger">{roster.error.message}</p>
            ) : (roster.data ?? []).length === 0 ? (
              <EmptyState icon={<Users size={18} />} title="No students in this course" action={<ButtonLink to={`/teacher/courses/${data.course.id}`} size="sm">Enroll students</ButtonLink>}>
                Enroll students in {data.course.code} so they can see and submit this assignment.
              </EmptyState>
            ) : rows.length === 0 ? (
              <EmptyState title="No students match this filter" />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[640px] text-sm">
                  <thead>
                    <tr className="border-b border-line text-left text-xs text-ink-3">
                      <th className="px-4 py-2 font-medium">Student</th>
                      <th className="px-4 py-2 font-medium">Status</th>
                      <th className="px-4 py-2 font-medium">Submitted</th>
                      <th className="px-4 py-2 text-right font-medium">Marks</th>
                      <th className="px-4 py-2"><span className="sr-only">Actions</span></th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {rows.map((r) => (
                      <tr key={r.student.id} className="hover:bg-canvas/60">
                        <td className="px-4 py-2.5">
                          <Link to={`/teacher/students/${r.student.id}`} className="flex items-center gap-2.5">
                            <Avatar name={r.student.full_name} size={28} />
                            <span className="min-w-0">
                              <span className="block truncate font-medium text-ink hover:text-accent">{r.student.full_name}</span>
                              <span className="block truncate text-xs text-ink-3">{r.student.email}{!r.enrolled && " · no longer enrolled"}</span>
                            </span>
                          </Link>
                        </td>
                        <td className="px-4 py-2.5"><WorkStateBadge state={r.state} inReview={r.grade?.status === "in_review"} /></td>
                        <td className="whitespace-nowrap px-4 py-2.5 text-ink-2">
                          {r.latest_submission ? (
                            <Link to={`/teacher/submissions/${r.latest_submission.id}`} className="hover:text-accent" title={formatDateTime(r.latest_submission.submitted_at)}>
                              {relativeTime(r.latest_submission.submitted_at)}{r.attempts > 1 && <span className="text-ink-3"> · #{r.attempts}</span>}
                            </Link>
                          ) : <span className="text-ink-3">—</span>}
                        </td>
                        <td className="tabular px-4 py-2.5 text-right">
                          {gradeLabel(r.grade, data.max_marks) ?? <span className="text-ink-3">—</span>}
                          {r.grade?.status === "in_review" && <span className="block text-2xs text-ink-3">not released</span>}
                        </td>
                        <td className="whitespace-nowrap px-4 py-2.5 text-right">
                          {r.latest_submission && (
                            <a href={api.teacher.fileUrl(r.latest_submission.id)} className="mr-1 inline-flex h-7 w-7 items-center justify-center rounded align-middle text-ink-3 hover:bg-subtle hover:text-ink" title="Download latest file" aria-label={`Download ${r.student.full_name}'s file`}>
                              <Download size={15} />
                            </a>
                          )}
                          <Button size="sm" variant={needsGrading(r) ? "primary" : "secondary"} onClick={() => setGrading(r)}>
                            {r.grade ? "Edit grade" : "Grade"}
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Section>

          <aside className="space-y-4">
            <Section>
              <div className="flex items-center gap-3 border-b border-line p-4">
                <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-subtle text-ink-2"><CalendarClock size={17} /></span>
                <div>
                  <p className="text-sm font-medium">{formatDateTime(data.deadline)}</p>
                  <p className="text-xs text-ink-3">{dueLabel(data.deadline)}</p>
                </div>
              </div>
              <DetailList
                items={[
                  { label: "Course", value: data.course.code },
                  { label: "Maximum marks", value: data.max_marks },
                  { label: "File types", value: data.allowed_file_types.map((t) => t.toUpperCase()).join(", ") },
                  { label: "Late submissions", value: data.allow_late_submissions ? "Accepted" : "Not accepted" },
                  { label: "Created", value: formatDateTime(data.created_at) },
                  { label: "Published", value: data.published_at && data.is_published ? formatDateTime(data.published_at) : "Not published" },
                ]}
              />
            </Section>
            <Section title={<AttachmentsHeading count={data.attachments.length} />}>
              {data.attachments.length ? (
                <AttachmentList items={data.attachments} url={(aid, inline) => api.teacher.attachmentUrl(id, aid, inline)} />
              ) : (
                <p className="px-4 py-3 text-sm text-ink-3">No reference files. <Link to={`/teacher/assignments/${id}/edit`} className="text-accent hover:underline">Add one</Link></p>
              )}
            </Section>
            <button onClick={() => setConfirmDelete(true)} className="flex items-center gap-1.5 px-1 text-sm text-danger hover:underline">
              <Trash2 size={14} /> Delete assignment
            </button>
          </aside>
        </div>

        <Section title="Description and instructions">
          <div className="space-y-4 p-4 sm:p-5">
            <p className="text-md text-ink">{data.description}</p>
            {data.instructions && <div className="whitespace-pre-wrap border-t border-line pt-4 text-base leading-7 text-ink-2">{data.instructions}</div>}
          </div>
        </Section>
      </div>

      <Dialog open={!!grading} onClose={() => setGrading(null)} labelledBy="grade-title" wide>
        {grading && (
          <div className="p-5">
            <div className="mb-4 flex items-start justify-between gap-3">
              <div>
                <h2 id="grade-title" className="text-md font-semibold">Grade {grading.student.full_name}</h2>
                <p className="text-sm text-ink-3">{data.title}</p>
              </div>
              <WorkStateBadge state={grading.state} inReview={grading.grade?.status === "in_review"} />
            </div>
            {grading.latest_submission && (
              <div className="mb-4 flex items-center justify-between gap-3 rounded-lg border border-line bg-canvas px-3 py-2.5 text-sm">
                <span className="min-w-0 truncate">
                  {grading.latest_submission.file_name} <span className="text-ink-3">· attempt {grading.latest_submission.attempt} · {formatDateTime(grading.latest_submission.submitted_at)}</span>
                </span>
                <span className="flex shrink-0 gap-1">
                  {grading.latest_submission.file_name.toLowerCase().endsWith(".pdf") && (
                    <a href={api.teacher.fileUrl(grading.latest_submission.id, true)} target="_blank" rel="noreferrer" className="inline-flex h-7 items-center gap-1 rounded px-2 text-accent hover:bg-accent-soft"><Eye size={14} />Preview</a>
                  )}
                  <a href={api.teacher.fileUrl(grading.latest_submission.id)} className="inline-flex h-7 items-center gap-1 rounded px-2 text-accent hover:bg-accent-soft"><Download size={14} />Download</a>
                </span>
              </div>
            )}
            <GradePanel
              assignmentId={id}
              studentId={grading.student.id}
              maxMarks={data.max_marks}
              grade={grading.grade}
              hasSubmission={!!grading.latest_submission}
              onCancel={() => setGrading(null)}
              onSaved={() => { setGrading(null); roster.reload(); a.reload(); }}
            />
          </div>
        )}
      </Dialog>

      <ConfirmDialog open={confirmDelete} title="Delete this assignment?" confirmLabel="Delete assignment" loading={deleting} onConfirm={doDelete} onClose={() => setConfirmDelete(false)}>
        <p>
          <span className="font-medium text-ink">{data.title}</span> will be removed for all students.
          {s.submitted > 0 && <> Submissions from {pluralize(s.submitted, "student")}, their grades and all uploaded files will be permanently deleted.</>} This can't be undone.
        </p>
      </ConfirmDialog>
    </>
  );
}

export type { WorkState };
