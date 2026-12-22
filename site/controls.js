// The controls that the map and the search share: filters and groups of buttons.

import { $, HORIZONS, el, swatch } from "./dom.js";
import { horizonLabel, typeLabel } from "./labels.js";

/** Draw the buttons again without taking the keyboard focus away from the one in use. */
function replaceButtons(container, ...nodes) {
  const at = [...container.querySelectorAll("button")].indexOf(document.activeElement);
  container.replaceChildren(...nodes);
  if (at >= 0) container.querySelectorAll("button")[at]?.focus({ preventScroll: true });
}

/**
 * Filters by horizon and type. They're the legend too, so each one has its color and its count.
 * One press isolates a horizon or a type; another one, or All, brings the rest back.
 */
export function renderFilters(rubric, items, { horizon, type }, onChange) {
  const chip = (attrs, on, count, changes, ...label) => {
    const button = el(
      "button",
      { class: "chip", type: "button", "aria-pressed": String(on), ...attrs },
      ...label,
      el("span", { class: "count" }, String(count))
    );
    button.disabled = !count && !on;
    button.onclick = () => onChange(changes);
    return button;
  };
  // Each count takes the other filter into account, so no choice leads to an empty map.
  const inType = items.filter((i) => !type || i.type === type);
  const inHorizon = items.filter((i) => !horizon || i.horizon === horizon);
  replaceButtons(
    $("ctl"),
    chip({ "data-all": "" }, !horizon && !type, items.length, { horizon: null, type: null }, "All"),
    ...HORIZONS.map((h) =>
      chip(
        { "data-hz": h, title: rubric.horizons[h].description },
        horizon === h,
        inType.filter((i) => i.horizon === h).length,
        { horizon: horizon === h ? null : h },
        swatch(h),
        horizonLabel(rubric, h)
      )
    ),
    el("span", { class: "sep", "aria-hidden": "true" }),
    ...Object.keys(rubric.types)
      .filter((t) => type === t || items.some((i) => i.type === t))
      .map((t) =>
        chip(
          { "data-tp": t },
          type === t,
          inHorizon.filter((i) => i.type === t).length,
          { type: type === t ? null : t },
          typeLabel(rubric, t)
        )
      )
  );
}

/** After a "+N" tile, go to the filter it turned on: from there it can be turned off. */
export function focusFilter(changes) {
  const [[name, value]] = Object.entries(changes);
  const chip = $("ctl").querySelector(name === "type" ? `[data-tp="${value}"]` : `[data-hz="${value}"]`);
  chip.focus({ preventScroll: true });
  chip.scrollIntoView({ block: "nearest", inline: "center" });
}

/** A group of buttons with one choice pressed. */
export function renderChoice(container, options, current, onChange) {
  replaceButtons(
    container,
    ...options.map(([value, label]) => {
      const button = el(
        "button",
        { type: "button", "data-value": value, "aria-pressed": String(value === current) },
        label
      );
      button.onclick = () => onChange(value);
      return button;
    })
  );
}

/** One horizon or type from the address. Old links can carry several ("H1,H2"): then, none. */
export function readFilters(params, rubric) {
  const one = (name, known) => (known.includes(params.get(name)) ? params.get(name) : null);
  return { horizon: one("horizon", HORIZONS), type: one("type", Object.keys(rubric.types)) };
}
