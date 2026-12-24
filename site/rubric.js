// How relevance is scored: one strip with the weights, and the detail on demand.

import { $, HORIZONS, el, swatch } from "./dom.js";

/** With the weights of the edition shown, or the rubric's own. */
export function renderRubric({ criteria, penalties, horizons, types, age }, editionWeights = {}) {
  const weightOf = ([key, criterion]) => editionWeights[key] ?? criterion.weight;
  $("weights").replaceChildren(
    ...Object.entries(criteria).map((entry) => {
      const [, criterion] = entry;
      const percent = `${Math.round(weightOf(entry) * 100)}%`;
      const measured = criterion.method === "computed";
      return el(
        "li",
        { class: measured ? null : "ai", style: { "flex-grow": String(weightOf(entry) * 100), "--w": percent } },
        el("i", {}),
        el("b", {}, `${criterion.label} ${percent}`),
        el("span", { class: "sub" }, measured ? "measured" : "judged by AI")
      );
    })
  );
  const list = (title, rows) => el("div", {}, el("h3", {}, title), el("ul", {}, ...rows));
  const entry = (name, text, mark) => el("li", {}, el("b", {}, mark, name), text);
  const horizonRow = (h) => entry(`${h} · ${horizons[h].label}`, horizons[h].description, swatch(h));
  $("full").replaceChildren(
    list(
      "Criteria",
      Object.values(criteria).map((c) => entry(c.label, c.description))
    ),
    list("Horizons (color)", HORIZONS.map(horizonRow)),
    list(
      "Types (map blocks)",
      Object.values(types).map((t) => entry(t.label, t.description))
    ),
    list("Penalties", [
      ...Object.values(penalties).map((p) => entry(`−${p.points} · ${p.label}`, p.description)),
      entry(
        `−${age.points_per_day} a day · Age`,
        `The map keeps the stories of the last ${age.hours} hours. Each one loses points as it gets older, so the new ones take over.`
      ),
      entry("Repeated stories", "A story already published in an earlier edition only comes back if it brings something new."),
    ])
  );
}
