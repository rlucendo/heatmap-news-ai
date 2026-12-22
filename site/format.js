// Text helpers. Dates are shown in English format (Dec 17) and parsed without time zones.

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function parts(isoDate) {
  const [year, month, day] = isoDate.split("-").map(Number);
  return { year, month: MONTHS[month - 1], day };
}

/** "2026-12-21" -> "Dec 21, 2026" (or "Dec 21" without the year). */
export function formatDate(isoDate, withYear = true) {
  const { year, month, day } = parts(isoDate);
  return withYear ? `${month} ${day}, ${year}` : `${month} ${day}`;
}

/** "2026-12-22T13:30:00+01:00" -> "1:30 PM", in the reader's time zone. */
export function formatTime(timestamp) {
  return new Date(timestamp).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
}

/** "2026-12-21", -6 -> "2026-12-15". Dates without time zones, as UTC days. */
export function addDays(isoDate, days) {
  const [year, month, day] = isoDate.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day + days)).toISOString().slice(0, 10);
}

/** "2026-12-14", "2026-12-21" -> "Dec 14–21"; across months "Nov 30–Dec 7"; across years with both years. */
export function formatRange(from, to) {
  if (from === to) return formatDate(from, false);
  const a = parts(from);
  const b = parts(to);
  if (a.year !== b.year) return `${formatDate(from)}–${formatDate(to)}`;
  if (a.month !== b.month) return `${a.month} ${a.day}–${b.month} ${b.day}`;
  return `${a.month} ${a.day}–${b.day}`;
}

/** "2026-12-22" -> "Tuesday", or "Tue" with "short". */
export function formatWeekday(isoDate, weekday = "long") {
  return new Date(`${isoDate}T00:00:00Z`).toLocaleDateString("en-US", { timeZone: "UTC", weekday });
}
