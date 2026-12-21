// The detail panel of an item, shared by the map and the search.

import { el, isWebUrl, round, swatch } from "./dom.js";

function penaltyLabel(points, rubric) {
  const entries = Object.values(rubric.penalties);
  // Find the combination of rubric penalties that adds up to these points.
  for (let mask = 1; mask < 1 << entries.length; mask++) {
    const chosen = entries.filter((_, i) => mask & (1 << i));
    if (chosen.reduce((sum, p) => sum + p.points, 0) === points) {
      return chosen.map((p) => p.label.toLowerCase()).join(" + ");
    }
  }
  return "";
}

/**
 * Fill `container` with the detail of an edition item.
 * `when` is the date line ("Dec 17", "Dec 17 · seen on 2 days"); `extra` are nodes added at the end.
 */
export function renderDetail(container, item, { rubric, weights, when, extra = [] }) {
  const typeLabel = rubric.types[item.type]?.label ?? item.type;
  const horizonLabel = `${item.horizon} · ${rubric.horizons[item.horizon].label}`;
  const breakdown = Object.entries(rubric.criteria).flatMap(([k, c]) => [
    el("span", {}, c.label, " ", el("span", { class: "w8" }, `${Math.round(weights[k] * 100)}%`)),
    el("span", { class: "bar" }, el("i", { style: { width: `${item.scores[k]}%` } })),
    el("span", { class: "v" }, String(item.scores[k])),
  ]);
  if (item.penalty) {
    breakdown.push(
      el("span", {}, "Penalty"),
      el("span", { class: "w8" }, penaltyLabel(item.penalty, rubric)),
      el("span", { class: "v" }, `−${item.penalty}`)
    );
  }
  const sources = item.sources.map((s) =>
    el(
      "li",
      {},
      isWebUrl(s.url) ? el("a", { href: s.url, target: "_blank", rel: "noopener noreferrer" }, s.name) : s.name
    )
  );
  container.replaceChildren(
    el("button", { class: "x", "aria-label": "Close" }, "×"),
    el("p", { class: "meta" }, `${typeLabel} · ${item.org} · ${when}`),
    el("h3", {}, item.title),
    el(
      "div",
      { class: "tags" },
      el("span", { class: "tag hz" }, swatch(item.horizon), horizonLabel),
      ...item.tags.map((t) => el("span", { class: "tag" }, t))
    ),
    el("p", {}, item.summary),
    el("p", { class: "why" }, el("b", {}, "Why it matters."), " ", item.why),
    el(
      "p",
      { class: "score" },
      el("span", { class: "big" }, round(item.relevance)),
      " ",
      el("span", {}, "/ 100 relevance")
    ),
    el("div", { class: "bd" }, ...breakdown),
    el("b", {}, "Sources"),
    el("ul", { class: "src" }, ...sources),
    ...extra
  );
}
