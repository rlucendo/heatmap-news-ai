// The rows of a list of stories, for the ranking and for the results of a search.

import { el, plural, round, swatch } from "./dom.js";
import { horizonLabel, typeName } from "./labels.js";

/**
 * @param {Array<object>} items
 * @param {object} rubric
 * @param {object} options
 * @param {(item: object) => string} options.keyOf - It goes in data-id.
 * @param {(item: object, n: number) => string} options.first - First column: the place or the date.
 * @param {(item: object) => boolean} [options.isNew]
 * @param {boolean} [options.dated] - The first column is a date, and the sources aren't known.
 */
export function listOf(items, rubric, { keyOf, first, isNew = () => false, dated = false }) {
  return el(
    "ol",
    { class: dated ? "rk dated" : "rk" },
    ...items.map((item, n) => {
      const type = typeName(rubric, item.type);
      const horizon = horizonLabel(rubric, item.horizon);
      return el(
        "li",
        {},
        el(
          "button",
          { type: "button", "data-id": keyOf(item), "data-h": item.horizon },
          el("span", { class: "n" }, first(item, n)),
          el(
            "span",
            {},
            el("span", { class: "tt" }, item.short_name),
            isNew(item) && el("span", { class: "badge" }, "New"),
            el(
              "span",
              { class: "mm" },
              el("span", { class: "wide" }, item.org),
              el("span", { class: "narrow" }, `${type} · ${horizon}`)
            )
          ),
          el("span", { class: "wide" }, type),
          el("span", { class: "wide h" }, swatch(item.horizon), horizon),
          !dated && el("span", { class: "wide sub" }, plural(item.sources.length, "source", "sources")),
          el(
            "span",
            { class: "sc" },
            el("span", { class: "bar" }, el("i", { style: { width: `${item.relevance}%` } })),
            round(item.relevance)
          )
        )
      );
    })
  );
}
