const dateFmt = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", year: "numeric" });
const dateTimeFmt = new Intl.DateTimeFormat(undefined, {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "numeric",
  minute: "2-digit",
});
const weekdayFmt = new Intl.DateTimeFormat(undefined, { weekday: "short", day: "numeric", month: "short" });
const timeFmt = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });
const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });

export const formatDate = (iso: string) => dateFmt.format(new Date(iso));
export const formatDateTime = (iso: string) => dateTimeFmt.format(new Date(iso));
export const formatTime = (iso: string) => timeFmt.format(new Date(iso));
export const formatWeekday = (iso: string) => weekdayFmt.format(new Date(iso));

export function relativeTime(iso: string, now = Date.now()) {
  const diff = new Date(iso).getTime() - now;
  const abs = Math.abs(diff);
  const min = 60_000, hour = 60 * min, day = 24 * hour;
  if (abs < min) return "just now";
  if (abs < hour) return rtf.format(Math.round(diff / min), "minute");
  if (abs < day) return rtf.format(Math.round(diff / hour), "hour");
  if (abs < 30 * day) return rtf.format(Math.round(diff / day), "day");
  return formatDate(iso);
}

/** "Due in 3 days", "Due tomorrow", "Closed 2 days ago" */
export function dueLabel(iso: string, now = Date.now()) {
  const past = new Date(iso).getTime() < now;
  return `${past ? "Closed" : "Due"} ${relativeTime(iso, now)}`;
}

export function hoursUntil(iso: string, now = Date.now()) {
  return (new Date(iso).getTime() - now) / 3_600_000;
}

export function formatBytes(n: number) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export function initials(name: string) {
  const parts = name.replace(/^(dr|prof|mr|ms|mrs)\.?\s+/i, "").trim().split(/\s+/);
  return ((parts[0]?.[0] ?? "") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase();
}

/** "Sara Khan" -> "Sara", "Dr. Imran Malik" -> "Dr. Malik" */
export function firstName(name: string) {
  const parts = name.trim().split(/\s+/);
  const title = parts[0]?.match(/^(dr|prof)\.?$/i);
  if (title && parts.length > 1) return `${parts[0].replace(/\.?$/, ".")} ${parts[parts.length - 1]}`;
  return parts[0] ?? name;
}

/** Value for <input type="datetime-local"> in the user's local timezone. */
export function toLocalInput(iso: string) {
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function greeting(d = new Date()) {
  const h = d.getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

export function pluralize(n: number, one: string, many = `${one}s`) {
  return `${n} ${n === 1 ? one : many}`;
}

export function duration(ms: number) {
  const m = Math.round(Math.abs(ms) / 60_000);
  if (m < 60) return pluralize(Math.max(m, 1), "minute");
  const h = Math.round(m / 60);
  if (h < 48) return pluralize(h, "hour");
  return pluralize(Math.round(h / 24), "day");
}
