import { Download, Eye, Paperclip, Trash2 } from "lucide-react";
import type { Attachment } from "../lib/types";
import { formatBytes } from "../lib/format";
import { FileBadge } from "./ui/Layout";

export function AttachmentList({
  items,
  url,
  onDelete,
  deleting,
}: {
  items: Attachment[];
  url: (id: number, inline?: boolean) => string;
  onDelete?: (a: Attachment) => void;
  deleting?: number | null;
}) {
  if (!items.length) return null;
  return (
    <ul className="divide-y divide-line">
      {items.map((a) => (
        <li key={a.id} className="flex items-center gap-3 px-4 py-2.5">
          <FileBadge name={a.file_name} />
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium" title={a.file_name}>{a.file_name}</p>
            <p className="text-xs text-ink-3">{formatBytes(a.file_size)}</p>
          </div>
          {a.content_type === "application/pdf" && (
            <a href={url(a.id, true)} target="_blank" rel="noreferrer" className="inline-flex h-7 w-7 items-center justify-center rounded text-ink-3 hover:bg-subtle hover:text-ink" title="Preview" aria-label={`Preview ${a.file_name}`}>
              <Eye size={15} />
            </a>
          )}
          <a href={url(a.id)} className="inline-flex h-7 w-7 items-center justify-center rounded text-ink-3 hover:bg-subtle hover:text-ink" title="Download" aria-label={`Download ${a.file_name}`}>
            <Download size={15} />
          </a>
          {onDelete && (
            <button onClick={() => onDelete(a)} disabled={deleting === a.id} className="inline-flex h-7 w-7 items-center justify-center rounded text-ink-3 hover:bg-danger-soft hover:text-danger disabled:opacity-50" title="Remove" aria-label={`Remove ${a.file_name}`}>
              <Trash2 size={15} />
            </button>
          )}
        </li>
      ))}
    </ul>
  );
}

export function AttachmentsHeading({ count }: { count: number }) {
  return (
    <span className="flex items-center gap-2">
      <Paperclip size={15} className="text-ink-3" />
      Reference material {count > 0 && <span className="tabular text-sm font-normal text-ink-3">{count}</span>}
    </span>
  );
}
