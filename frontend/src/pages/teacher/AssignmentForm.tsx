import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Upload } from "lucide-react";
import { api, ApiError } from "../../lib/api";
import { useConfig } from "../../lib/config";
import { formatBytes, formatDateTime, pluralize, toLocalInput } from "../../lib/format";
import type { Attachment, Course, FileType, TeacherAssignment } from "../../lib/types";
import { AttachmentList, AttachmentsHeading } from "../../components/Attachments";
import { Button, ButtonLink } from "../../components/ui/Button";
import { Checkbox, TextArea, TextField, inputClass } from "../../components/ui/Field";
import { Alert, EmptyState, ErrorState } from "../../components/ui/Feedback";
import { FileBadge, PageHeader, Section } from "../../components/ui/Layout";
import { PageLoader } from "../../components/ui/Spinner";
import { useToast } from "../../components/ui/Toast";
import { cn } from "../../lib/cn";
import { NotFound } from "../NotFound";

type K = "course" | "title" | "description" | "instructions" | "date" | "time" | "max_marks" | "types";
const TYPE_OPTIONS: { value: FileType; label: string }[] = [
  { value: "pdf", label: "PDF" },
  { value: "docx", label: "Word (DOCX)" },
];

function defaultDeadline() {
  const d = new Date();
  d.setDate(d.getDate() + 7);
  d.setHours(23, 59, 0, 0);
  return toLocalInput(d.toISOString());
}

export default function AssignmentForm() {
  const params = useParams();
  const [search] = useSearchParams();
  const editing = params.id !== undefined;
  const id = Number(params.id);
  const navigate = useNavigate();
  const toast = useToast();
  const { attachment_extensions, max_upload_mb } = useConfig();
  const fileInput = useRef<HTMLInputElement>(null);

  const [courses, setCourses] = useState<Course[] | null>(null);
  const [loaded, setLoaded] = useState<TeacherAssignment | null>(null);
  const [loadError, setLoadError] = useState<Error | null>(null);

  const initial = defaultDeadline();
  const [courseId, setCourseId] = useState<number | "">(search.get("course") ? Number(search.get("course")) : "");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [instructions, setInstructions] = useState("");
  const [date, setDate] = useState(initial.slice(0, 10));
  const [time, setTime] = useState(initial.slice(11, 16));
  const [maxMarks, setMaxMarks] = useState("100");
  const [types, setTypes] = useState<FileType[]>(["pdf", "docx"]);
  const [late, setLate] = useState(false);
  const [attachments, setAttachments] = useState<Attachment[]>([]);
  const [pending, setPending] = useState<File[]>([]); // chosen before the assignment exists
  const [fileError, setFileError] = useState("");
  const [uploading, setUploading] = useState(false);
  const [removing, setRemoving] = useState<number | null>(null);

  const [errors, setErrors] = useState<Partial<Record<K, string>>>({});
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState<"draft" | "publish" | null>(null);

  useEffect(() => {
    const load = async () => {
      try {
        const cs = await api.teacher.courses();
        setCourses(cs);
        if (!editing && cs.length === 1) setCourseId((c) => c || cs[0].id);
        if (editing) {
          const a = await api.teacher.assignment(id);
          setLoaded(a);
          setCourseId(a.course.id);
          setTitle(a.title);
          setDescription(a.description);
          setInstructions(a.instructions ?? "");
          const local = toLocalInput(a.deadline);
          setDate(local.slice(0, 10));
          setTime(local.slice(11, 16));
          setMaxMarks(String(a.max_marks));
          setTypes(a.allowed_file_types);
          setLate(a.allow_late_submissions);
          setAttachments(a.attachments);
        }
      } catch (e) {
        setLoadError(e as Error);
      }
    };
    load();
  }, [editing, id]);

  const clear = (k: K) => errors[k] && setErrors((e) => ({ ...e, [k]: "" }));
  const totalFiles = attachments.length + pending.length;

  const pickFiles = async (files: FileList | null) => {
    setFileError("");
    if (!files?.length) return;
    const list = Array.from(files);
    for (const f of list) {
      const ext = "." + (f.name.split(".").pop() ?? "").toLowerCase();
      if (!attachment_extensions.includes(ext)) return setFileError(`"${f.name}" isn't an accepted type (${attachment_extensions.join(", ")}).`);
      if (f.size > max_upload_mb * 1024 * 1024) return setFileError(`"${f.name}" is larger than ${max_upload_mb} MB.`);
    }
    if (totalFiles + list.length > 5) return setFileError("An assignment can have at most 5 reference files.");
    if (!editing) return setPending((p) => [...p, ...list]);
    setUploading(true);
    try {
      for (const f of list) {
        const att = await api.teacher.addAttachment(id, f);
        setAttachments((x) => [...x, att]);
      }
      toast("success", list.length === 1 ? "Reference file uploaded." : `${list.length} reference files uploaded.`);
    } catch (e) {
      setFileError(e instanceof ApiError ? e.message : "Upload failed.");
    } finally {
      setUploading(false);
    }
  };

  const removeAttachment = async (a: Attachment) => {
    setRemoving(a.id);
    try {
      await api.teacher.deleteAttachment(id, a.id);
      setAttachments((x) => x.filter((y) => y.id !== a.id));
    } catch (e) {
      toast("error", e instanceof ApiError ? e.message : "Could not remove the file.");
    } finally {
      setRemoving(null);
    }
  };

  const submit = async (publish: boolean, e?: FormEvent) => {
    e?.preventDefault();
    const deadline = date && time ? new Date(`${date}T${time}`) : null;
    const t = title.trim().replace(/\s+/g, " ");
    const mm = Number(maxMarks);
    const errs: Partial<Record<K, string>> = {
      course: courseId === "" ? "Choose a course." : "",
      title: !t ? "Title is required." : t.length < 3 ? "Title must be at least 3 characters." : "",
      description: description.trim().length < 10 ? "Write a short description of at least 10 characters." : "",
      date: !date ? "Choose a date." : "",
      time: !time ? "Choose a time." : "",
      max_marks: !Number.isInteger(mm) || mm < 1 || mm > 1000 ? "Enter a whole number from 1 to 1000." : "",
      types: types.length === 0 ? "Choose at least one file type." : "",
    };
    if (deadline && publish && deadline.getTime() <= Date.now() && !(editing && loaded?.is_published)) errs.date = "A published assignment needs a deadline in the future.";
    setErrors(errs);
    setFormError("");
    if (Object.values(errs).some(Boolean) || !deadline) return;

    const body = {
      course_id: Number(courseId),
      title: t,
      description: description.trim(),
      instructions: instructions.trim() || null,
      deadline: deadline.toISOString(),
      max_marks: mm,
      allowed_file_types: types,
      allow_late_submissions: late,
      is_published: publish,
    };
    setSaving(publish ? "publish" : "draft");
    try {
      const saved = editing ? await api.teacher.updateAssignment(id, body) : await api.teacher.createAssignment(body);
      let failed = 0;
      for (const f of pending) {
        try {
          await api.teacher.addAttachment(saved.id, f);
        } catch {
          failed++;
        }
      }
      if (failed) toast("error", `${pluralize(failed, "reference file")} couldn't be uploaded. Add them again from Edit.`);
      toast(
        "success",
        publish ? (editing && loaded?.is_published ? "Changes saved." : `"${t}" is published to ${saved.course.code}.`) : editing ? "Saved as draft." : "Draft saved. Students can't see it until you publish.",
      );
      navigate(`/teacher/assignments/${saved.id}`);
    } catch (err) {
      if (err instanceof ApiError && Object.keys(err.fieldErrors).length) {
        const fe = err.fieldErrors;
        setErrors({ course: fe.course_id, title: fe.title, description: fe.description, instructions: fe.instructions, date: fe.deadline, max_marks: fe.max_marks, types: fe.allowed_file_types });
      } else setFormError(err instanceof Error ? err.message : "Could not save the assignment.");
    } finally {
      setSaving(null);
    }
  };

  if (loadError) {
    if ((loadError as ApiError).status === 404) return <NotFound inApp />;
    return <ErrorState error={loadError} />;
  }
  if (!courses || (editing && !loaded)) return <PageLoader />;

  if (courses.length === 0) {
    return (
      <div className="mx-auto max-w-3xl">
        <PageHeader back={{ to: "/teacher/assignments", label: "Assignments" }} title="New assignment" />
        <Section>
          <EmptyState title="Create a course first" action={<ButtonLink to="/teacher/courses?new=1" variant="primary">Create a course</ButtonLink>}>
            Every assignment belongs to a course, and only students enrolled in that course will see it.
          </EmptyState>
        </Section>
      </div>
    );
  }

  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const preview = date && time ? new Date(`${date}T${time}`) : null;
  const isPublished = editing && loaded!.is_published;

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader
        back={editing ? { to: `/teacher/assignments/${id}`, label: loaded!.title } : { to: "/teacher/assignments", label: "Assignments" }}
        title={editing ? "Edit assignment" : "New assignment"}
        description={editing ? <>Created {formatDateTime(loaded!.created_at)} · last updated {formatDateTime(loaded!.updated_at)}</> : "Save as a draft to finish later, or publish to make it visible to enrolled students."}
      />
      <form onSubmit={(e) => submit(editing ? isPublished : true, e)} noValidate className="space-y-6">
        {formError && <Alert tone="error">{formError}</Alert>}
        {editing && loaded!.submission_count > 0 && (
          <Alert tone="info">
            {pluralize(loaded!.submission_count, "student has", "students have")} already submitted. Changing the deadline won't change the status of existing submissions.
          </Alert>
        )}

        <Section title="Details">
          <div className="space-y-5 p-4 sm:p-5">
            <div className="space-y-1.5">
              <label htmlFor="course" className="text-sm font-medium">Course</label>
              <select
                id="course"
                className={cn(inputClass, errors.course && "border-danger")}
                value={courseId}
                onChange={(e) => { setCourseId(e.target.value ? Number(e.target.value) : ""); clear("course"); }}
              >
                <option value="">Choose a course…</option>
                {courses.map((c) => <option key={c.id} value={c.id}>{c.code} · {c.name} ({pluralize(c.student_count, "student")})</option>)}
              </select>
              {errors.course ? <p className="text-sm text-danger">{errors.course}</p> : <p className="text-sm text-ink-3">Only students enrolled in this course will see the assignment. <Link to="/teacher/courses" className="text-accent hover:underline">Manage courses</Link></p>}
            </div>
            <TextField label="Title" value={title} onChange={(e) => { setTitle(e.target.value); clear("title"); }} error={errors.title} placeholder="e.g. Lab 4: Recurrent Neural Networks" maxLength={200} />
            <TextArea
              label="Description"
              rows={3}
              value={description}
              onChange={(e) => { setDescription(e.target.value); clear("description"); }}
              error={errors.description}
              placeholder="One or two sentences on what this assignment is about."
              maxLength={2000}
            />
            <TextArea
              label="Detailed instructions"
              optional
              rows={10}
              value={instructions}
              onChange={(e) => { setInstructions(e.target.value); clear("instructions"); }}
              error={errors.instructions}
              placeholder={"Requirements, deliverables, formatting, marking scheme…"}
              hint={<span className="tabular">{instructions.length.toLocaleString()} / 20,000 characters · line breaks are kept</span>}
              maxLength={20000}
            />
          </div>
        </Section>

        <Section title="Deadline and grading">
          <div className="space-y-5 p-4 sm:p-5">
            <div>
              <div className="grid gap-4 sm:grid-cols-3">
                <TextField label="Due date" type="date" value={date} onChange={(e) => { setDate(e.target.value); clear("date"); }} error={errors.date} />
                <TextField label="Due time" type="time" value={time} onChange={(e) => { setTime(e.target.value); clear("time"); }} error={errors.time} />
                <TextField label="Maximum marks" inputMode="numeric" value={maxMarks} onChange={(e) => { setMaxMarks(e.target.value); clear("max_marks"); }} error={errors.max_marks} />
              </div>
              {preview && !isNaN(preview.getTime()) && (
                <p className="mt-2 text-sm text-ink-3">Due {formatDateTime(preview.toISOString())} ({tz}). Students see it in their own time zone.</p>
              )}
            </div>
            <fieldset className="space-y-2">
              <legend className="text-sm font-medium">Accepted file types</legend>
              <div className="flex flex-wrap gap-2">
                {TYPE_OPTIONS.map((o) => {
                  const on = types.includes(o.value);
                  return (
                    <label key={o.value} className={cn("flex h-9 cursor-pointer items-center gap-2 rounded border px-3 text-sm", on ? "border-accent bg-accent-soft text-accent-ink" : "border-line-strong bg-surface text-ink-2 hover:bg-subtle")}>
                      <input type="checkbox" className="accent-[rgb(var(--accent))]" checked={on} onChange={() => { setTypes((t) => (on ? t.filter((x) => x !== o.value) : [...t, o.value])); clear("types"); }} />
                      {o.label}
                    </label>
                  );
                })}
              </div>
              {errors.types ? <p className="text-sm text-danger">{errors.types}</p> : <p className="text-sm text-ink-3">Files are checked on the server. Maximum {max_upload_mb} MB each.</p>}
            </fieldset>
            <div className="rounded-lg border border-line bg-canvas/60 p-3.5">
              <Checkbox label="Accept late submissions" description="Students can still submit after the deadline. Late files are clearly marked." checked={late} onChange={(e) => setLate(e.target.checked)} />
            </div>
          </div>
        </Section>

        <Section
          title={<AttachmentsHeading count={totalFiles} />}
          action={
            <Button type="button" size="sm" icon={<Upload size={14} />} onClick={() => fileInput.current?.click()} loading={uploading} disabled={totalFiles >= 5}>
              Add file
            </Button>
          }
        >
          <input ref={fileInput} type="file" multiple accept={attachment_extensions.join(",")} className="hidden" onChange={(e) => { pickFiles(e.target.files); e.target.value = ""; }} />
          {totalFiles === 0 ? (
            <p className="px-4 py-5 text-sm text-ink-3">Optional. Attach a brief, dataset, template or slides ({attachment_extensions.map((x) => x.slice(1).toUpperCase()).join(", ")}, up to 5 files).</p>
          ) : (
            <>
              <AttachmentList items={attachments} url={(aid, inline) => api.teacher.attachmentUrl(id, aid, inline)} onDelete={removeAttachment} deleting={removing} />
              {pending.length > 0 && (
                <ul className={cn("divide-y divide-line", attachments.length > 0 && "border-t border-line")}>
                  {pending.map((f, i) => (
                    <li key={i} className="flex items-center gap-3 px-4 py-2.5">
                      <FileBadge name={f.name} />
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-medium">{f.name}</p>
                        <p className="text-xs text-ink-3">{formatBytes(f.size)} · uploads when you save</p>
                      </div>
                      <button type="button" className="text-sm text-ink-3 hover:text-danger" onClick={() => setPending((p) => p.filter((_, j) => j !== i))}>Remove</button>
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
          {fileError && <p className="border-t border-line px-4 py-2.5 text-sm text-danger">{fileError}</p>}
        </Section>

        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:items-center sm:justify-end">
          <ButtonLink to={editing ? `/teacher/assignments/${id}` : "/teacher/assignments"}>Cancel</ButtonLink>
          {(!editing || !isPublished) && (
            <Button type="button" onClick={() => submit(false)} loading={saving === "draft"} disabled={!!saving}>
              Save as draft
            </Button>
          )}
          <Button type="submit" variant="primary" loading={saving === "publish"} disabled={!!saving}>
            {isPublished ? "Save changes" : "Publish assignment"}
          </Button>
        </div>
      </form>
    </div>
  );
}
