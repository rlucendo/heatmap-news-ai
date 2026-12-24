// The detail panel of an item, shared by the map and the search.

import { el, isWebUrl, pageUrl, plural, round } from "./dom.js";
import { formatDate } from "./format.js";
import { horizonLabel, typeName } from "./labels.js";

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

/** Add "Earlier on the map" to a story: links to index records of earlier editions, if any. */
export function addEarlier(container, records) {
  if (!records.length) return;
  container.querySelector(".ai-note").before(
    el(
      "div",
      { class: "src earlier" },
      el("b", {}, "Earlier on the map"),
      el(
        "ul",
        {},
        ...records.map((r) =>
          el(
            "li",
            {},
            el("a", { href: pageUrl({ d: r.edition_id, item: r.id }) }, r.short_name),
            el("span", { class: "sub" }, `\u00a0· ${formatDate(r.edition_id, false)}`)
          )
        )
      )
    )
  );
}

const hostOf = (url) => new URL(url).hostname.replace(/^www\./, "");

function arrowIcon() {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const attrs = { viewBox: "0 0 16 16", width: 16, height: 16, fill: "none", stroke: "currentColor" };
  const line = { "stroke-width": 2, "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true" };
  for (const [name, value] of Object.entries({ ...attrs, ...line })) svg.setAttribute(name, value);
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", "M5 11 11 5M6 5h5v5");
  svg.append(path);
  return svg;
}

/**
 * Fill `container` with a story: why it matters, what happened, where to read it and,
 * only then, its score. `when` is the date line ("Dec 17", "Dec 17 · seen on 2 days").
 */
export function renderDetail(container, item, { rubric, weights, when }) {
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
  if (item.age_points) {
    breakdown.push(
      el("span", {}, "Age"),
      el("span", { class: "w8" }, `on the map since ${formatDate(item.edition_id, false)}`),
      el("span", { class: "v" }, `−${round(item.age_points)}`)
    );
  }
  const newTab = { target: "_blank", rel: "noopener noreferrer" };
  const main = item.sources.find((s) => isWebUrl(s.url));
  const others = item.sources.filter((s) => s !== main);
  container.replaceChildren(
    el("button", { class: "x", type: "button", "aria-label": "Close" }, "×"),
    el("button", { class: "back", type: "button" }, el("span", { "aria-hidden": "true" }, "‹"), "Briefing"),
    el(
      "p",
      { class: "meta" },
      el("span", { class: "hz", "data-h": item.horizon }, horizonLabel(rubric, item.horizon)),
      `${typeName(rubric, item.type)} · ${item.org} · ${when}`
    ),
    el("h2", { id: "story-title" }, item.title),
    el("div", { class: "why" }, el("b", {}, "Why it matters"), el("p", {}, item.why)),
    el("p", { class: "text" }, item.summary),
    el("div", { class: "tags" }, ...item.tags.map((t) => el("span", { class: "tag" }, t))),
    ...(main
      ? [
          el("a", { class: "read", href: main.url, ...newTab }, `Read at ${hostOf(main.url)}`, arrowIcon()),
          // "Bloomberg · via Techmeme": the button already says where it leads.
          el("p", { class: "via" }, `Found via ${main.name.split(" · via ").pop()}`),
        ]
      : []),
    ...(others.length
      ? [
          el(
            "div",
            { class: "src also" },
            el("b", {}, "Also covered by"),
            el(
              "ul",
              {},
              ...others.map((s) =>
                el("li", {}, isWebUrl(s.url) ? el("a", { href: s.url, ...newTab }, s.name) : s.name)
              )
            )
          ),
        ]
      : []),
    el(
      "div",
      { class: "score" },
      el("span", { class: "big" }, round(item.relevance)),
      el("span", { class: "sub" }, ` / 100 relevance · ${plural(item.sources.length, "source", "sources")}`),
      el("div", { class: "bd" }, ...breakdown)
    ),
    el("p", { class: "ai-note" }, "Written by AI. Check the sources before you rely on it.")
  );
}
