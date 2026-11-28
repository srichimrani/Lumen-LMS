import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { DoorOpen, FilePlus2, Pencil, Search, Settings2, Trash2, UserPlus, Users } from "lucide-react";
import { api, ApiError } from "../../lib/api";
import { dueLabel, formatDate, pluralize } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";
import type { CourseStudent } from "../../lib/types";
import { CourseFormDialog } from "../../components/CourseFormDialog";
import { Button, ButtonLink } from "../../components/ui/Button";
import { Badge } from "../../components/ui/Badge";
import { ConfirmDialog, Dialog } from "../../components/ui/Dialog";
import { EmptyState, ErrorState } from "../../components/ui/Feedback";
import { inputClass } from "../../components/ui/Field";
import { Avatar, PageHeader, Section } from "../../components/ui/Layout";
import { PageLoader } from "../../components/ui/Spinner";
import { DeadlineBadge, EnrollmentBadge, PublishBadge } from "../../components/ui/StatusBadges";
import { useToast } from "../../components/ui/Toast";
import { NotFound } from "../NotFound";

export default function CourseDetail() {
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const toast = useToast();
  const course = useAsync(() => api.teacher.course(id), [id]);
  const roster = useAsync(() => api.teacher.courseStudents(id), [id]);
  const former = useAsync(() => api.teacher.courseStudents(id, "former"), [id]);
  const assignments = useAsync(() => api.teacher.assignments(id), [id]);
  const [editing, setEditing] = useState(false);
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<CourseStudent | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  if (course.loading && !course.data) return <PageLoader />;
  if (course.error) return (course.error as ApiError).status === 404 ? <NotFound inApp /> : <ErrorState error={course.error} onRetry={course.reload} />;
  const c = course.data!;

  const remove = async () => {
    if (!removing) return;
    setBusy(true);
    try {
      await api.teacher.unenroll(id, removing.id);
      toast("success", `${removing.full_name} was removed from ${c.code}.`);
      setRemoving(null);
      roster.reload();
      former.reload();
      course.reload();
    } catch (e) {
      toast("error", e instanceof ApiError ? e.message : "Could not remove the student.");
    } finally {
      setBusy(false);
    }
  };

  const del = async () => {
    setBusy(true);
    try {
      await api.teacher.deleteCourse(id);
      toast("success", `${c.code} was deleted.`);
      navigate("/teacher/courses", { replace: true });
    } catch (e) {
      toast("error", e instanceof ApiError ? e.message : "Could not delete the course.");
      setConfirmDelete(false);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <PageHeader
        back={{ to: "/teacher/courses", label: "Courses" }}
        title={<>{c.code} · {c.name}</>}
        description={c.description ?? `Created ${formatDate(c.created_at)}`}
        actions={
          <>
            <Button icon={<Pencil size={14} />} onClick={() => setEditing(true)}>Edit</Button>
            <ButtonLink to={`/teacher/assignments/new?course=${id}`} variant="primary" icon={<FilePlus2 size={15} />}>New assignment</ButtonLink>
          </>
        }
      />
      <Section className="mb-6">
        <div className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex min-w-0 items-start gap-3">
            <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-accent-soft text-accent"><DoorOpen size={16} /></span>
            <div className="min-w-0">
              <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                Enrollment <EnrollmentBadge open={c.enrollment_open} requiresCode={c.requires_code} />
              </p>
              <p className="mt-0.5 text-sm text-ink-3">
                {!c.enrollment_open
                  ? "Hidden from Explore Courses. Only students you add by email can join."
                  : c.requires_code
                    ? "Listed in Explore Courses. Students join with the enrollment code you shared. The code is stored securely and isn't shown here."
                    : "Listed in Explore Courses. Any student can join directly."}{" "}
                {pluralize(c.student_count, "student")} enrolled.
              </p>
            </div>
          </div>
          <Button size="sm" icon={<Settings2 size={14} />} onClick={() => setEditing(true)} className="shrink-0">Enrollment settings</Button>
        </div>
      </Section>
      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <Section
          title={<>Students <span className="tabular font-normal text-ink-3">{roster.data?.length ?? ""}</span></>}
          action={<Button size="sm" icon={<UserPlus size={14} />} onClick={() => setAdding(true)}>Add students</Button>}
        >
          {roster.loading && !roster.data ? (
            <p className="p-4 text-sm text-ink-3">Loading…</p>
          ) : !roster.data?.length ? (
            <EmptyState icon={<Users size={18} />} title="No students enrolled" action={<Button size="sm" variant="primary" onClick={() => setAdding(true)}>Add students</Button>}>
              Enrolled students see this course's published assignments on their dashboard.
            </EmptyState>
          ) : (
            <ul className="divide-y divide-line">
              {roster.data.map((s) => (
                <li key={s.id} className="flex items-center gap-3 px-4 py-2.5">
                  <Avatar name={s.full_name} size={30} />
                  <Link to={`/teacher/students/${s.id}`} className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium hover:text-accent">{s.full_name}</p>
                    <p className="truncate text-xs text-ink-3">{s.email} · enrolled {formatDate(s.enrolled_at)}</p>
                  </Link>
                  <button onClick={() => setRemoving(s)} className="text-sm text-ink-3 hover:text-danger">Remove</button>
                </li>
              ))}
            </ul>
          )}
        </Section>

        <Section title={<>Assignments <span className="tabular font-normal text-ink-3">{assignments.data?.length ?? ""}</span></>}>
          {assignments.loading && !assignments.data ? (
            <p className="p-4 text-sm text-ink-3">Loading…</p>
          ) : !assignments.data?.length ? (
            <EmptyState title="No assignments yet" action={<ButtonLink to={`/teacher/assignments/new?course=${id}`} size="sm">Create one</ButtonLink>}>
              Assignments you create for {c.code} appear here.
            </EmptyState>
          ) : (
            <ul className="divide-y divide-line">
              {assignments.data.map((a) => (
                <li key={a.id}>
                  <Link to={`/teacher/assignments/${a.id}`} className="flex items-center gap-3 px-4 py-3 hover:bg-canvas/70">
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium">{a.title}</p>
                      <p className="mt-0.5 text-xs text-ink-3">{dueLabel(a.deadline)} · {a.stats.submitted}/{a.stats.enrolled} submitted · {a.stats.graded} graded</p>
                    </div>
                    {a.is_published ? <DeadlineBadge deadline={a.deadline} /> : <PublishBadge published={false} />}
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Section>
      </div>
      {!!former.data?.length && (
        <Section
          className="mt-6"
          title={<>No longer enrolled <span className="tabular font-normal text-ink-3">{former.data.length}</span></>}
        >
          <p className="border-b border-line px-4 py-2.5 text-sm text-ink-3">
            Their submissions, grades and feedback are kept and still appear on each assignment's roster. They don't count toward the enrolled total.
          </p>
          <ul className="divide-y divide-line">
            {former.data.map((s) => (
              <li key={s.id} className="flex items-center gap-3 px-4 py-2.5">
                <Avatar name={s.full_name} size={30} />
                <Link to={`/teacher/students/${s.id}`} className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium text-ink-2 hover:text-accent">{s.full_name}</p>
                  <p className="truncate text-xs text-ink-3">{s.email}</p>
                </Link>
                <span className="shrink-0 text-right text-xs text-ink-3">
                  <Badge tone="neutral">{s.status === "left" ? "Unenrolled" : "Removed by you"}</Badge>
                  {s.ended_at && <span className="mt-0.5 block">{formatDate(s.ended_at)}</span>}
                </span>
              </li>
            ))}
          </ul>
        </Section>
      )}
      <button onClick={() => setConfirmDelete(true)} className="mt-6 flex items-center gap-1.5 px-1 text-sm text-danger hover:underline">
        <Trash2 size={14} /> Delete course
      </button>

      <CourseFormDialog open={editing} course={c} onClose={() => setEditing(false)} onSaved={(u) => { setEditing(false); course.setData(u); toast("success", "Course updated."); }} />
      <AddStudentsDialog open={adding} courseId={id} enrolled={new Set(roster.data?.map((s) => s.id))} onClose={() => setAdding(false)} onDone={(msg) => { setAdding(false); toast("success", msg); roster.reload(); former.reload(); course.reload(); }} />
      <ConfirmDialog open={!!removing} title="Remove student from course?" confirmLabel="Remove" loading={busy} onConfirm={remove} onClose={() => setRemoving(null)}>
        {removing?.full_name} will no longer see {c.code}'s assignments. Their past submissions and grades are kept.
      </ConfirmDialog>
      <ConfirmDialog open={confirmDelete} title="Delete this course?" confirmLabel="Delete course" loading={busy} onConfirm={del} onClose={() => setConfirmDelete(false)}>
        {c.assignment_count > 0
          ? `${c.code} still has ${pluralize(c.assignment_count, "assignment")}. Delete them first, then delete the course.`
          : `${c.code} and its enrollments will be removed. Students' accounts are not affected.`}
      </ConfirmDialog>
    </>
  );
}

const EMAIL = /^[^\s@,;]+@[^\s@,;]+\.[^\s@,;]+$/;

/** Parse a pasted list of emails (one per line, or separated by commas, semicolons or spaces). */
function parseEmails(text: string) {
  const parts = text.split(/[\s,;]+/).map((p) => p.trim().toLowerCase()).filter(Boolean);
  const unique = [...new Set(parts)];
  return { valid: unique.filter((e) => EMAIL.test(e)), invalid: unique.filter((e) => !EMAIL.test(e)) };
}

function AddStudentsDialog({ open, courseId, enrolled, onClose, onDone }: { open: boolean; courseId: number; enrolled: Set<number>; onClose: () => void; onDone: (msg: string) => void }) {
  // Only students already in this teacher's classes are listed; anyone else is added by email.
  const known = useAsync(() => (open ? api.teacher.students() : Promise.resolve([])), [open]);
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const candidates = useMemo(() => {
    const n = q.trim().toLowerCase();
    return (known.data ?? []).filter((s) => !enrolled.has(s.id) && (!n || s.full_name.toLowerCase().includes(n) || s.email.includes(n)));
  }, [known.data, enrolled, q]);
  const emails = parseEmails(text);
  const total = emails.valid.length + picked.size;

  const toggle = (id: number) => setPicked((p) => { const n = new Set(p); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const reset = () => { setText(""); setPicked(new Set()); setQ(""); setError(""); };
  const save = async () => {
    if (emails.invalid.length) return setError(`Check ${emails.invalid.length === 1 ? "this address" : "these addresses"}: ${emails.invalid.join(", ")}`);
    setSaving(true);
    setError("");
    try {
      const r = await api.teacher.enroll(courseId, { emails: emails.valid, student_ids: [...picked] });
      if (r.not_found.length && r.enrolled === 0) {
        setText(r.not_found.join("\n"));
        setError(r.message);
        return;
      }
      reset();
      onDone(r.message);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not enroll students.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onClose={saving ? () => undefined : () => { reset(); onClose(); }} labelledBy="add-students-title" wide>
      <div className="p-5 pb-4">
        <h2 id="add-students-title" className="text-md font-semibold">Add students</h2>
        <p className="mt-1 text-sm text-ink-3">Enter the emails your students registered with. They'll see this course's published assignments right away.</p>
        <label htmlFor="enroll-emails" className="mt-4 block text-sm font-medium">Student emails</label>
        <textarea
          id="enroll-emails"
          rows={4}
          className={`${inputClass} mt-1.5 h-auto py-2 font-mono text-[13px]`}
          placeholder={"ayesha.siddiqui@student.university.edu\nhamza.qureshi@student.university.edu"}
          value={text}
          onChange={(e) => { setText(e.target.value); setError(""); }}
        />
        <p className="mt-1 text-xs text-ink-3">
          One per line, or separated by commas.{emails.valid.length ? ` ${pluralize(emails.valid.length, "address", "addresses")} entered.` : ""}
        </p>
      </div>
      {candidates.length > 0 && (
        <div className="border-t border-line">
          <div className="flex items-center justify-between gap-3 px-5 pt-3">
            <p className="text-sm font-medium">From your other classes</p>
            {(known.data ?? []).length > 6 && (
              <div className="relative w-44">
                <Search size={14} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-3" />
                <input className={`${inputClass} h-8 pl-8 text-sm`} placeholder="Search" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search your students" />
              </div>
            )}
          </div>
          <div className="mt-2 max-h-56 overflow-y-auto">
            {candidates.map((s) => (
              <label key={s.id} className="flex cursor-pointer items-center gap-3 px-5 py-2 hover:bg-canvas">
                <input type="checkbox" className="h-4 w-4 accent-[rgb(var(--accent))]" checked={picked.has(s.id)} onChange={() => toggle(s.id)} />
                <Avatar name={s.full_name} size={26} />
                <span className="min-w-0">
                  <span className="block truncate text-sm font-medium">{s.full_name}</span>
                  <span className="block truncate text-xs text-ink-3">{s.email}</span>
                </span>
              </label>
            ))}
          </div>
        </div>
      )}
      {error && <p className="border-t border-line px-5 pt-3 text-sm text-danger" role="alert">{error}</p>}
      <div className="flex items-center justify-end gap-2 border-t border-line px-5 py-3">
        <Button onClick={() => { reset(); onClose(); }} disabled={saving}>Cancel</Button>
        <Button variant="primary" onClick={save} loading={saving} disabled={total === 0}>
          {total ? `Enroll ${pluralize(total, "student")}` : "Enroll"}
        </Button>
      </div>
    </Dialog>
  );
}
