import { Download } from "lucide-react";
import { Link } from "react-router-dom";
import type { Submission } from "../lib/types";
import { formatBytes, formatDateTime } from "../lib/format";
import { Badge } from "./ui/Badge";
import { FileBadge } from "./ui/Layout";
import { SubmissionStatusBadge } from "./ui/StatusBadges";

/** Student-facing submission history. */
export function SubmissionTable({ rows, showAssignment = true, fileUrl }: { rows: Submission[]; showAssignment?: boolean; fileUrl: (id: number) => string }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[640px] text-sm">
        <thead>
          <tr className="border-b border-line text-left text-xs font-medium text-ink-3">
            <th className="px-4 py-2 font-medium">File</th>
            {showAssignment && <th className="px-4 py-2 font-medium">Assignment</th>}
            <th className="px-4 py-2 font-medium">Attempt</th>
            <th className="px-4 py-2 font-medium">Submitted</th>
            <th className="px-4 py-2 font-medium">Status</th>
            <th className="w-12 px-4 py-2"><span className="sr-only">Download</span></th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {rows.map((s) => (
            <tr key={s.id} className="hover:bg-canvas/60">
              <td className="px-4 py-2.5">
                <div className="flex items-center gap-2.5">
                  <FileBadge name={s.file_name} />
                  <div className="min-w-0">
                    <p className="max-w-[220px] truncate font-medium text-ink" title={s.file_name}>{s.file_name}</p>
                    <p className="text-xs text-ink-3">{formatBytes(s.file_size)}</p>
                  </div>
                </div>
              </td>
              {showAssignment && (
                <td className="px-4 py-2.5">
                  <Link to={`/student/assignments/${s.assignment.id}`} className="text-ink hover:text-accent">{s.assignment.title}</Link>
                </td>
              )}
              <td className="tabular px-4 py-2.5 text-ink-2">
                #{s.attempt} {s.is_latest && <Badge tone="accent" className="ml-1">Latest</Badge>}
              </td>
              <td className="tabular whitespace-nowrap px-4 py-2.5 text-ink-2">{formatDateTime(s.submitted_at)}</td>
              <td className="px-4 py-2.5"><SubmissionStatusBadge status={s.status} /></td>
              <td className="px-4 py-2.5 text-right">
                <a href={fileUrl(s.id)} className="inline-flex h-7 w-7 items-center justify-center rounded text-ink-3 hover:bg-subtle hover:text-ink" title="Download file" aria-label={`Download ${s.file_name}`}>
                  <Download size={15} />
                </a>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
