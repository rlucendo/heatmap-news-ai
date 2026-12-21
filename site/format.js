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

/**
 * ["A", "B"] -> "A and B"; ["A", "B", "C"] -> "A, B, and C".
 * The serial comma keeps names that contain "and" readable ("Mistral 5 Nano and Flash, and Freehand").
 */
export function joinNames(names) {
  if (names.length <= 1) return names.join("");
  if (names.length === 2) return `${names[0]} and ${names[1]}`;
  return `${names.slice(0, -1).join(", ")}, and ${names[names.length - 1]}`;
}

/** Headline for the top items: "Top three: A, B and C." */
export function topLine(names) {
  const label = ["", "Top item", "Top two", "Top three"][Math.min(names.length, 3)];
  return names.length ? `${label}: ${joinNames(names.slice(0, 3))}.` : "";
}
