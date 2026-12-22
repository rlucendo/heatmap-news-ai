// Small helpers shared by the map and the search.
// All text from the data goes in through text nodes (el() below), never as HTML.

export const HORIZONS = ["H1", "H2", "H3"];
export const $ = (id) => document.getElementById(id);

/** Create an element. Children can be nodes or strings; strings become text nodes. */
export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "style") for (const [prop, v] of Object.entries(value)) node.style.setProperty(prop, v);
    else node.setAttribute(key, String(value));
  }
  node.append(...children.flat().filter((c) => c !== undefined && c !== null && c !== false));
  return node;
}

export const swatch = (horizon) => el("span", { class: "sw", "data-h": horizon, "aria-hidden": "true" });
export const isWebUrl = (url) => /^https?:\/\//i.test(url);
export const round = (n) => String(Math.round(n));

export async function getJSON(url) {
  const response = await fetch(url, { cache: "no-cache" });
  if (!response.ok) throw new Error(`${url}: HTTP ${response.status}`);
  return response.json();
}

export const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

/** A shareable address for an edition: its view, its filters and optionally a story. */
export function pageUrl({ d, view, horizon, type, by, item }) {
  const params = new URLSearchParams();
  if (d) params.set("d", d);
  if (view === "week") params.set("view", "week");
  if (horizon) params.set("horizon", horizon);
  if (type) params.set("type", type);
  if (by === "horizon") params.set("by", by);
  if (item) params.set("item", item);
  const query = params.toString();
  return query ? `?${query}` : "./";
}
