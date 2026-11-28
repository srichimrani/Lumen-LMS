import { useRef, useState, type DragEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { CheckCircle2, UploadCloud, X } from "lucide-react";
import { api, ApiError } from "../../lib/api";
import { useConfig } from "../../lib/config";
import { formatBytes, formatDateTime } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";
import type { Submission } from "../../lib/types";
import { Button, ButtonLink } from "../../components/ui/Button";
import { Alert, ErrorState } from "../../components/ui/Feedback";
import { DetailList, FileBadge, PageHeader, Section } from "../../components/ui/Layout";
import { PageLoader } from "../../components/ui/Spinner";
import { SubmissionStatusBadge } from "../../components/ui/StatusBadges";
import { cn } from "../../lib/cn";
import { NotFound } from "../NotFound";

export default function SubmitAssignment() {
  const id = Number(useParams().id);
  const { max_upload_mb } = useConfig();
  const a = useAsync(() => api.student.assignment(id), [id]);
  const allowed_extensions = (a.data?.allowed_file_types ?? ["pdf", "docx"]).map((t) => `.${t}`);
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState("");
  const [submitError, setSubmitError] = useState("");
  const [uploading, setUploading] = useState(false);
  const [done, setDone] = useState<Submission | null>(null);
  const [drag, setDrag] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const accept = allowed_extensions.join(",");
  const typesLabel = allowed_extensions.map((e) => e.slice(1).toUpperCase()).join(" or ");

  const pick = (f: File | undefined | null) => {
    setSubmitError("");
    if (!f) return;
    const ext = "." + (f.name.split(".").pop() ?? "").toLowerCase();
    if (!allowed_extensions.includes(ext)) {
      setFile(null);
      return setFileError(`"${f.name}" isn't a ${typesLabel} file.`);
    }
    if (f.size === 0) {
      setFile(null);
      return setFileError("This file is empty.");
    }
    if (f.size > max_upload_mb * 1024 * 1024) {
      setFile(null);
      return setFileError(`This file is ${formatBytes(f.size)}. The maximum size is ${max_upload_mb} MB.`);
    }
    setFileError("");
    setFile(f);
  };

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDrag(false);
    pick(e.dataTransfer.files?.[0]);
  };

  const submit = async () => {
    if (!file) return setFileError("Choose a file to submit.");
    setUploading(true);
    setSubmitError("");
    try {
      setDone(await api.student.submit(id, file));
    } catch (e) {
      setSubmitError(e instanceof ApiError ? e.message : "Upload failed. Please try again.");
    } finally {
      setUploading(false);
    }
  };

  if (a.loading) return <PageLoader />;
  if (a.error) {
    if ((a.error as { status?: number }).status === 404) return <NotFound inApp />;
    return <ErrorState error={a.error} onRetry={a.reload} />;
  }
  const data = a.data!;

  if (done) {
    return (
      <div className="mx-auto max-w-lg pt-4">
        <Section>
          <div className="flex flex-col items-center px-6 pb-6 pt-8 text-center">
            <span className="flex h-11 w-11 items-center justify-center rounded-full bg-ok-soft text-ok">
              <CheckCircle2 size={22} />
            </span>
            <h1 className="mt-4 text-xl font-semibold">Submission received</h1>
            <p className="mt-1 text-sm text-ink-2">Your file for <span className="font-medium text-ink">{data.title}</span> has been saved.</p>
          </div>
          <div className="border-t border-line">
            <DetailList
              items={[
                { label: "File", value: <span className="break-all">{done.file_name}</span> },
                { label: "Size", value: formatBytes(done.file_size) },
                { label: "Attempt", value: `#${done.attempt}` },
                { label: "Received", value: formatDateTime(done.submitted_at) },
                { label: "Status", value: <SubmissionStatusBadge status={done.status} /> },
              ]}
            />
          </div>
          <div className="flex flex-col-reverse gap-2 border-t border-line p-4 sm:flex-row sm:justify-end">
            <ButtonLink to="/student/submissions">View my submissions</ButtonLink>
            <ButtonLink to={`/student/assignments/${id}`} variant="primary">Back to assignment</ButtonLink>
          </div>
        </Section>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader back={{ to: `/student/assignments/${id}`, label: data.title }} title="Submit assignment" description={<>Due {formatDateTime(data.deadline)}</>} />

      {!data.can_submit ? (
        <Alert tone="warning" title="Submissions are closed">
          {data.grade ? "This assignment has been graded, so it can't be resubmitted." : data.attempts >= 5 ? "You've used all your attempts." : "The deadline for this assignment has passed."} <Link to={`/student/assignments/${id}`} className="underline">Back to assignment</Link>
        </Alert>
      ) : (
        <Section>
          <div className="space-y-4 p-4 sm:p-5">
            {data.latest_submission && (
              <Alert tone="info">
                You already submitted <span className="font-medium">{data.latest_submission.file_name}</span>. Uploading a new file creates attempt #{data.latest_submission.attempt + 1}; earlier attempts stay in your history.
              </Alert>
            )}
            {submitError && <Alert tone="error">{submitError}</Alert>}

            {file ? (
              <div className="flex items-center gap-3 rounded-lg border border-line bg-canvas px-3 py-3">
                <FileBadge name={file.name} />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">{file.name}</p>
                  <p className="text-xs text-ink-3">{formatBytes(file.size)}</p>
                </div>
                <button onClick={() => setFile(null)} disabled={uploading} className="rounded p-1.5 text-ink-3 hover:bg-subtle hover:text-ink" aria-label="Remove file">
                  <X size={16} />
                </button>
              </div>
            ) : (
              <div
                onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
                onDragLeave={() => setDrag(false)}
                onDrop={onDrop}
                onClick={() => input.current?.click()}
                onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
                role="button"
                tabIndex={0}
                className={cn(
                  "flex cursor-pointer flex-col items-center rounded-lg border border-dashed px-6 py-10 text-center transition-colors",
                  drag ? "border-accent bg-accent-soft" : fileError ? "border-danger/50 bg-danger-soft/40" : "border-line-strong hover:border-ink-3 hover:bg-canvas",
                )}
              >
                <UploadCloud size={22} className="text-ink-3" />
                <p className="mt-3 text-sm font-medium">
                  Drop your file here, or <span className="text-accent">browse</span>
                </p>
                <p className="mt-1 text-xs text-ink-3">{typesLabel} · up to {max_upload_mb} MB</p>
              </div>
            )}
            <input ref={input} type="file" accept={accept} className="hidden" onChange={(e) => { pick(e.target.files?.[0]); e.target.value = ""; }} />
            {fileError && <p className="text-sm text-danger">{fileError}</p>}
          </div>
          <div className="flex justify-end gap-2 border-t border-line bg-canvas/50 px-4 py-3 sm:px-5">
            <ButtonLink to={`/student/assignments/${id}`}>Cancel</ButtonLink>
            <Button variant="primary" onClick={submit} loading={uploading} disabled={!file}>
              {uploading ? "Uploading" : "Submit file"}
            </Button>
          </div>
        </Section>
      )}
    </div>
  );
}
