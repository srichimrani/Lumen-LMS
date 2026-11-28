import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { BookOpen, Eye, EyeOff, FilePlus2, MoreHorizontal, Pencil, Search, Send, Trash2 } from "lucide-react";
import { api, ApiError } from "../../lib/api";
import { dueLabel, formatDateTime, pluralize } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";
import type { TeacherAssignment } from "../../lib/types";
import { ButtonLink } from "../../components/ui/Button";
import { ConfirmDialog } from "../../components/ui/Dialog";
import { EmptyState, ErrorState } from "../../components/ui/Feedback";
import { inputClass } from "../../components/ui/Field";
import { PageHeader, Section, Segmented } from "../../components/ui/Layout";
import { Skeleton } from "../../components/ui/Spinner";
import { DeadlineBadge, PublishBadge } from "../../components/ui/StatusBadges";
import { Progress } from "../../components/ui/Progress";
import { useToast } from "../../components/ui/Toast";
import { RowMenu } from "../../components/ui/RowMenu";

type Filter = "all" | "open" | "closed" | "draft";

export default function TeacherAssignments() {
  const { data, error, loading, reload, setData } = useAsync(() => api.teacher.assignments());
  const courses = useAsync(() => api.teacher.courses());
  const [courseId, setCourseId] = useState<number | "">("");
  const navigate = useNavigate();
  const toast = useToast();
  const [filter, setFilter] = useState<Filter>("all");
  const [q, setQ] = useState("");
  const [toDelete, setToDelete] = useState<TeacherAssignment | null>(null);
  const [deleting, setDeleting] = useState(false);

  const rows = useMemo(() => {
    const now = Date.now();
    const needle = q.trim().toLowerCase();
    return (data ?? []).filter((a) => {
      const open = a.is_published && new Date(a.deadline).getTime() >= now;
      const closed = a.is_published && !open;
      const ok = filter === "all" || (filter === "open" && open) || (filter === "closed" && closed) || (filter === "draft" && !a.is_published);
      return ok && (courseId === "" || a.course.id === courseId) && (!needle || a.title.toLowerCase().includes(needle));
    });
  }, [data, filter, q, courseId]);

  const inCourse = (data ?? []).filter((a) => courseId === "" || a.course.id === courseId);
  const openCount = inCourse.filter((a) => a.is_published && new Date(a.deadline).getTime() >= Date.now()).length;
  const draftCount = inCourse.filter((a) => !a.is_published).length;

  const togglePublish = async (a: TeacherAssignment) => {
    try {
      const upd = a.is_published ? await api.teacher.unpublish(a.id) : await api.teacher.publish(a.id);
      setData((xs) => (xs ?? []).map((x) => (x.id === a.id ? upd : x)));
      toast("success", upd.is_published ? `"${a.title}" is published.` : `"${a.title}" is now a draft.`);
    } catch (e) {
      toast("error", e instanceof ApiError ? e.message : "Could not update the assignment.");
    }
  };

  const confirmDelete = async () => {
    if (!toDelete) return;
    setDeleting(true);
    try {
      await api.teacher.deleteAssignment(toDelete.id);
      setData((xs) => (xs ?? []).filter((x) => x.id !== toDelete.id));
      toast("success", `"${toDelete.title}" was deleted.`);
      setToDelete(null);
    } catch (e) {
      toast("error", e instanceof ApiError ? e.message : "Could not delete the assignment.");
    } finally {
      setDeleting(false);
    }
  };

  return (
    <>
      <PageHeader
        title="Assignments"
        description="Create assignments, publish them to a course, and track submissions and grading."
        actions={<ButtonLink to="/teacher/assignments/new" variant="primary" icon={<FilePlus2 size={15} />}>New assignment</ButtonLink>}
      />
      {error ? (
        <ErrorState error={error} onRetry={reload} />
      ) : (
        <Section>
          <div className="flex flex-col gap-3 border-b border-line p-3 sm:flex-row sm:items-center sm:justify-between">
            <Segmented
              value={filter}
              onChange={setFilter}
              options={[
                { value: "all", label: "All", count: data ? inCourse.length : undefined },
                { value: "open", label: "Open", count: data ? openCount : undefined },
                { value: "closed", label: "Closed", count: data ? inCourse.length - openCount - draftCount : undefined },
                { value: "draft", label: "Drafts", count: data ? draftCount : undefined },
              ]}
            />
            <div className="flex flex-col gap-2 sm:flex-row">
            <select className={`${inputClass} h-8 text-sm sm:w-48`} value={courseId} onChange={(e) => setCourseId(e.target.value ? Number(e.target.value) : "")} aria-label="Filter by course">
              <option value="">All courses</option>
              {courses.data?.map((c) => <option key={c.id} value={c.id}>{c.code} · {c.name}</option>)}
            </select>
            <div className="relative sm:w-56">
              <Search size={15} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-3" />
              <input className={`${inputClass} h-8 pl-8 text-sm`} placeholder="Search by title" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search assignments" />
            </div>
            </div>
          </div>

          {loading ? (
            <div className="space-y-3 p-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-12" />)}</div>
          ) : !data?.length ? (
            <EmptyState icon={<BookOpen size={18} />} title="No assignments yet" action={<ButtonLink to="/teacher/assignments/new" variant="primary">Create your first assignment</ButtonLink>}>
              Create an assignment for one of your courses. Save it as a draft, then publish it when it's ready for students.
            </EmptyState>
          ) : rows.length === 0 ? (
            <EmptyState icon={<Search size={18} />} title="No matching assignments">Try a different filter or search term.</EmptyState>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[760px] text-sm">
                <thead>
                  <tr className="border-b border-line text-left text-xs text-ink-3">
                    <th className="px-4 py-2 font-medium">Title</th>
                    <th className="px-4 py-2 font-medium">Deadline</th>
                    <th className="px-4 py-2 font-medium">Status</th>
                    <th className="w-40 px-4 py-2 font-medium">Submitted</th>
                    <th className="px-4 py-2 text-right font-medium">To grade</th>
                    <th className="w-12 px-2 py-2"><span className="sr-only">Actions</span></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {rows.map((a) => (
                    <tr key={a.id} className="hover:bg-canvas/60">
                      <td className="max-w-[320px] px-4 py-3">
                        <Link to={`/teacher/assignments/${a.id}`} className="block truncate font-medium text-ink hover:text-accent">{a.title}</Link>
                        <p className="mt-0.5 truncate text-xs text-ink-3">{a.course.code} · {a.max_marks} marks · {a.allowed_file_types.map((t) => t.toUpperCase()).join("/")}</p>
                      </td>
                      <td className="whitespace-nowrap px-4 py-3">
                        <p className="tabular text-ink">{formatDateTime(a.deadline)}</p>
                        <p className="text-xs text-ink-3">{dueLabel(a.deadline)}</p>
                      </td>
                      <td className="px-4 py-3">{a.is_published ? <DeadlineBadge deadline={a.deadline} /> : <PublishBadge published={false} />}</td>
                      <td className="px-4 py-3">
                        <p className="tabular text-xs text-ink-2">{a.stats.submitted} of {pluralize(a.stats.enrolled, "student")}</p>
                        <Progress value={a.stats.submitted} max={a.stats.enrolled} className="mt-1" />
                      </td>
                      <td className="tabular px-4 py-3 text-right">
                        {a.stats.needs_grading > 0 ? <Link to={`/teacher/assignments/${a.id}`} className="font-medium text-accent hover:underline">{a.stats.needs_grading}</Link> : <span className="text-ink-3">0</span>}
                      </td>
                      <td className="px-2 py-3 text-right">
                        <RowMenu
                          label={`Actions for ${a.title}`}
                          trigger={<MoreHorizontal size={16} />}
                          items={[
                            { label: "Open and grade", icon: <Eye size={14} />, onSelect: () => navigate(`/teacher/assignments/${a.id}`) },
                            { label: "Edit", icon: <Pencil size={14} />, onSelect: () => navigate(`/teacher/assignments/${a.id}/edit`) },
                            a.is_published
                              ? { label: "Unpublish", icon: <EyeOff size={14} />, onSelect: () => togglePublish(a) }
                              : { label: "Publish", icon: <Send size={14} />, onSelect: () => togglePublish(a) },
                            { label: "Delete", icon: <Trash2 size={14} />, danger: true, onSelect: () => setToDelete(a) },
                          ]}
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Section>
      )}

      <ConfirmDialog
        open={!!toDelete}
        title="Delete this assignment?"
        confirmLabel="Delete assignment"
        loading={deleting}
        onConfirm={confirmDelete}
        onClose={() => setToDelete(null)}
      >
        <p>
          <span className="font-medium text-ink">{toDelete?.title}</span> will be removed for all students.
          {toDelete && toDelete.submission_count > 0 ? (
            <> Its submissions from {pluralize(toDelete.submission_count, "student")}, their grades and the uploaded files will be permanently deleted.</>
          ) : null}{" "}
          This can't be undone.
        </p>
      </ConfirmDialog>
    </>
  );
}
