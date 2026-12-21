// Search over the whole archive: suggestions while typing, alias expansion ("Claude" finds
// Opus, Sonnet, Claude Code...), and results as a summary, a strip of weeks, a treemap and
// a list by month, with filters and a detail that shows what came earlier.
// The archive (index files and entities) loads only when the search is used; an edition
// only when one of its items is opened.

import { renderDetail } from "./detail.js";
import { $, HORIZONS, el, getJSON, round, swatch } from "./dom.js";
import { addDays, formatDate } from "./format.js";
import { squarify } from "./treemap.js";
import MiniSearch from "./vendor/minisearch-7.2.0.js";

const PERIODS = [
  ["all", "All time"],
  ["90", "90 days"],
  ["30", "30 days"],
  ["7", "7 days"],
];
const MONTHS = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];
const SUGGESTIONS = 8;
const EARLIER = 6;
const MAP_ITEMS = 40;
const STRIP_WEEKS = 26;

// Archive

let archivePromise = null;

/** Index records, entities and the full-text index, loaded once. */
export function loadArchive(manifest) {
  archivePromise ??= (async () => {
    const files = manifest.index ?? [];
    const [entities, ...indexes] = await Promise.all([
      getJSON("data/entities.json"),
      ...files.map((file) => getJSON(`data/${file}`)),
    ]);
    const records = indexes.flatMap((index) => index.items).map((r) => ({ ...r, key: `${r.edition_id}/${r.id}` }));
    const text = new MiniSearch({
      idField: "key",
      fields: ["short_name", "title", "org", "entities", "tags", "summary"],
      extractField: (doc, name) => (Array.isArray(doc[name]) ? doc[name].join(" ") : doc[name]),
      searchOptions: {
        prefix: true,
        // Typos: one edit in words of 4-5 letters, two from 6 (a swap like "agnets" is two).
        fuzzy: (term) => (term.length >= 6 ? 2 : term.length >= 4 ? 1 : false),
        combineWith: "AND",
        boost: { short_name: 3, entities: 3, title: 2, org: 2 },
      },
    });
    text.addAll(records);
    return {
      entities,
      records,
      byKey: new Map(records.map((r) => [r.key, r])),
      familyOf: new Map(entities.entities.map((e) => [e.name.toLowerCase(), e.family])),
      text,
    };
  })();
  return archivePromise;
}

/** The family a query names, by its name or one of its aliases: "claude", "opus" -> Claude. */
export function familyFor(query, families) {
  const q = query.trim().toLowerCase();
  return families.find((f) => f.name.toLowerCase() === q || f.aliases.some((a) => a.toLowerCase() === q));
}

/** Matching items, each once (its latest edition), and the family the query named, if any. */
export function find(archive, query) {
  const family = familyFor(query, archive.entities.families);
  const keys = new Set();
  if (family) {
    // Aliases are exact names ("Opus", "Fable"): matched as written, without typos or prefixes.
    for (const alias of family.aliases) {
      for (const hit of archive.text.search(alias, { prefix: false, fuzzy: false })) keys.add(hit.id);
    }
  } else {
    for (const hit of archive.text.search(query)) keys.add(hit.id);
  }
  if (family) {
    for (const r of archive.records) {
      if (r.entities.some((e) => archive.familyOf.get(e.toLowerCase()) === family.name)) keys.add(r.key);
    }
  }
  const latest = new Map();
  for (const key of keys) {
    const record = archive.byKey.get(key);
    const seen = latest.get(record.id);
    if (!seen || record.edition_id > seen.edition_id) latest.set(record.id, record);
  }
  return { family, results: [...latest.values()].sort((a, b) => b.relevance - a.relevance) };
}

// Suggestions

function suggestions(archive, typed) {
  const q = typed.trim().toLowerCase();
  if (q.length < 2) return [];
  const counts = new Map();
  const add = (name, count) => {
    const key = name.toLowerCase();
    if (!counts.has(key)) counts.set(key, { name, count });
  };
  for (const f of archive.entities.families) {
    if (f.count && [f.name, ...f.aliases].some((n) => n.toLowerCase().includes(q))) add(f.name, f.count);
  }
  for (const e of archive.entities.entities) if (e.name.toLowerCase().includes(q)) add(e.name, e.count);
  const tally = (pick) => {
    const found = new Map();
    for (const r of archive.records) {
      for (const value of pick(r)) if (value.toLowerCase().includes(q)) found.set(value, (found.get(value) ?? 0) + 1);
    }
    for (const [name, count] of found) add(name, count);
  };
  tally((r) => [r.org]);
  tally((r) => r.tags);
  const startsWith = (s) => (s.name.toLowerCase().startsWith(q) ? 0 : 1);
  return [...counts.values()]
    .sort((a, b) => startsWith(a) - startsWith(b) || b.count - a.count || a.name.localeCompare(b.name))
    .slice(0, SUGGESTIONS);
}

let attached = false;

/** Suggestions under the search box: arrows to move, Enter to choose, Escape to close. */
export async function attachSuggestions(manifest) {
  if (attached) return;
  attached = true;
  const input = $("q");
  const list = $("suggest");
  const archive = await loadArchive(manifest);
  let active = -1;

  const close = () => {
    list.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    active = -1;
  };
  const choose = (name) => {
    input.value = name;
    close();
    input.form.requestSubmit();
  };
  const highlight = (n) => {
    const options = list.querySelectorAll("[role=option]");
    active = (n + options.length) % options.length;
    options.forEach((o, i) => o.setAttribute("aria-selected", String(i === active)));
    input.setAttribute("aria-activedescendant", options[active].id);
  };
  const update = () => {
    const found = suggestions(archive, input.value);
    if (!found.length) return close();
    list.replaceChildren(
      ...found.map((s, i) =>
        el(
          "li",
          { id: `suggest-${i}`, role: "option", "aria-selected": "false", "data-name": s.name },
          s.name,
          el("span", { class: "count" }, ` · ${s.count}`)
        )
      )
    );
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
    active = -1;
  };

  input.addEventListener("input", update);
  input.addEventListener("keydown", (e) => {
    if (list.hidden) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      highlight(active + (e.key === "ArrowDown" ? 1 : -1));
    } else if (e.key === "Enter" && active >= 0) {
      e.preventDefault();
      choose(list.querySelectorAll("[role=option]")[active].dataset.name);
    } else if (e.key === "Escape") {
      // Close the list but keep the words (a search box would otherwise clear them).
      e.preventDefault();
      close();
    }
  });
  // mousedown, so that the choice lands before the input loses focus.
  list.addEventListener("mousedown", (e) => {
    const option = e.target.closest("[role=option]");
    if (option) {
      e.preventDefault();
      choose(option.dataset.name);
    }
  });
  input.addEventListener("blur", () => setTimeout(close, 100));
  if (document.activeElement === input && input.value) update();
}

// Results

function weekOf(isoDate) {
  const [year, month, day] = isoDate.split("-").map(Number);
  const weekday = (new Date(Date.UTC(year, month - 1, day)).getUTCDay() + 6) % 7;
  return addDays(isoDate, -weekday);
}

function monthLabel(isoDate) {
  const [year, month] = isoDate.split("-").map(Number);
  return `${MONTHS[month - 1]} ${year}`;
}

class SearchView {
  constructor(manifest, rubric, archive, params) {
    this.manifest = manifest;
    this.rubric = rubric;
    this.archive = archive;
    this.query = params.get("q").trim();
    const list = (name, all) => {
      const value = params.get(name);
      return new Set(value ? value.split(",").filter((v) => all.includes(v)) : all);
    };
    this.horizons = list("horizon", HORIZONS);
    this.types = list("type", Object.keys(rubric.types));
    this.period = PERIODS.some(([p]) => p === params.get("period")) ? params.get("period") : "all";
    this.week = /^\d{4}-\d{2}-\d{2}$/.test(params.get("week") ?? "") ? params.get("week") : null;
    this.group = params.get("group") === "type" ? "type" : "entity";
    this.latest = manifest.editions[0]?.edition_id;
    this.editions = new Map();
    ({ family: this.family, results: this.all } = find(archive, this.query));
  }

  label() {
    return this.family ? this.family.name : `“${this.query}”`;
  }

  matching() {
    const cutoff = this.period === "all" ? "" : addDays(this.latest, 1 - Number(this.period));
    return this.all.filter(
      (r) =>
        this.horizons.has(r.horizon) &&
        this.types.has(r.type) &&
        r.edition_id >= cutoff &&
        (!this.week || weekOf(r.edition_id) === this.week)
    );
  }

  url(changes = {}) {
    const params = new URLSearchParams({ q: this.query });
    const state = { ...this, ...changes };
    if (state.horizons.size < HORIZONS.length) params.set("horizon", [...state.horizons].join(","));
    if (state.types.size < Object.keys(this.rubric.types).length) params.set("type", [...state.types].join(","));
    if (state.period !== "all") params.set("period", state.period);
    if (state.week) params.set("week", state.week);
    if (state.group !== "entity") params.set("group", state.group);
    if (changes.d) params.set("d", changes.d);
    if (changes.item) params.set("item", changes.item);
    return `?${params}`;
  }

  render(requested) {
    document.title = `AI News Map · Search: ${this.query}`;
    $("q").value = this.query;
    $("note").hidden = true;
    document.querySelector(".ranking").hidden = true;
    const index = this.manifest.index?.at(-1);
    if (index) {
      $("json").setAttribute("href", `data/${index}`);
      $("json").textContent = "Archive index (JSON)";
    }
    this.renderFilters();
    this.renderResults();
    if (requested.d && requested.item) this.show(requested.d, requested.item, false);
    // Redraw when the width changes (not the height, which the drawing itself sets).
    let width = $("box").clientWidth;
    new ResizeObserver(() => {
      if ($("box").clientWidth !== width) {
        width = $("box").clientWidth;
        this.renderResults();
      }
    }).observe($("box"));
  }

  update() {
    history.replaceState(null, "", this.url());
    this.renderFilters();
    this.renderResults();
  }

  renderFilters() {
    const chip = (attrs, on, ...label) => el("button", { class: "chip", "aria-pressed": String(on), ...attrs }, ...label);
    $("ctl").replaceChildren(
      ...HORIZONS.map((h) =>
        chip({ "data-hz": h }, this.horizons.has(h), swatch(h), `${h} · ${this.rubric.horizons[h].label}`)
      ),
      el("span", { class: "sep", "aria-hidden": "true" }),
      ...Object.entries(this.rubric.types).map(([key, t]) => chip({ "data-tp": key }, this.types.has(key), t.label)),
      el("span", { class: "sep", "aria-hidden": "true" }),
      ...PERIODS.map(([key, label]) => chip({ class: "chip period", "data-period": key }, this.period === key, label))
    );
    $("ctl").onclick = (e) => {
      const button = e.target.closest("button");
      if (!button) return;
      const toggle = (set, value) => (set.has(value) ? set.delete(value) : set.add(value));
      if (button.dataset.hz) toggle(this.horizons, button.dataset.hz);
      if (button.dataset.tp) toggle(this.types, button.dataset.tp);
      if (button.dataset.period) this.period = button.dataset.period;
      this.update();
    };
  }

  renderResults() {
    const results = this.matching();
    const box = $("box");
    box.classList.add("results");
    box.style.height = "";

    const earliest = results.map((r) => r.edition_id).sort()[0];
    $("lede").replaceChildren(
      el("span", { class: "ed" }, `${this.label()} · ${results.length} ${results.length === 1 ? "item" : "items"}`),
      results.length ? ` since ${formatDate(earliest, false)}.` : ". Try another word or fewer filters."
    );
    $("figs").replaceChildren(
      ...HORIZONS.map((h) =>
        el(
          "li",
          {},
          el("b", {}, String(results.filter((r) => r.horizon === h).length)),
          swatch(h),
          el("span", {}, this.rubric.horizons[h].label.toLowerCase())
        )
      )
    );
    if (!this.all.length) {
      box.replaceChildren(el("p", { class: "msg" }, `Nothing on the map matches ${this.label()}.`));
      return;
    }

    const map = el("div", { class: "results-map", role: "group", "aria-label": "Results by group" });
    box.replaceChildren(this.weekStrip(), this.groupToggle(), map, this.monthList(results));
    this.drawMap(map, results);
    box.onclick = (e) => {
      const target = e.target.closest("[data-key]");
      if (target) {
        const record = this.archive.byKey.get(target.dataset.key);
        this.show(record.edition_id, record.id, true);
      }
    };
  }

  weekStrip() {
    const all = this.all.filter((r) => this.horizons.has(r.horizon) && this.types.has(r.type));
    const totals = new Map();
    for (const r of all) totals.set(weekOf(r.edition_id), (totals.get(weekOf(r.edition_id)) ?? 0) + r.relevance);
    const last = weekOf(this.latest);
    const first = this.all.length ? weekOf(this.all.map((r) => r.edition_id).sort()[0]) : last;
    const start = first > addDays(last, -7 * (STRIP_WEEKS - 1)) ? first : addDays(last, -7 * (STRIP_WEEKS - 1));
    const shown = [];
    for (let w = start; w <= last; w = addDays(w, 7)) shown.push(w);
    const top = Math.max(1, ...totals.values());
    const cells = shown.map((w) => {
      const total = totals.get(w) ?? 0;
      return el(
        "li",
        {},
        el(
          "button",
          {
            "data-week": w,
            "aria-pressed": String(this.week === w),
            style: { "--level": String(total ? 0.25 + 0.75 * (total / top) : 0) },
            title: `Week of ${formatDate(w)}: relevance ${round(total)}`,
            "aria-label": `Week of ${formatDate(w)}`,
          },
          ""
        )
      );
    });
    const strip = el(
      "div",
      { class: "weeks" },
      el("span", { class: "weeks-label" }, "By week"),
      el("ol", {}, ...cells),
      this.week ? el("button", { class: "link", "data-week": "" }, "All weeks") : null
    );
    strip.onclick = (e) => {
      const button = e.target.closest("button[data-week]");
      if (!button) return;
      e.stopPropagation();
      this.week = button.dataset.week && button.dataset.week !== this.week ? button.dataset.week : null;
      this.update();
    };
    return strip;
  }

  groupToggle() {
    const toggle = el(
      "div",
      { class: "views group" },
      ...[
        ["entity", "By entity"],
        ["type", "By type"],
      ].map(([key, label]) =>
        el("button", { "data-group": key, "aria-pressed": String(this.group === key) }, label)
      )
    );
    toggle.onclick = (e) => {
      const button = e.target.closest("button[data-group]");
      if (!button) return;
      e.stopPropagation();
      this.group = button.dataset.group;
      this.update();
    };
    return toggle;
  }

  /** The entity a result is grouped under: one of the family, or one that matches the words. */
  groupOf(record) {
    if (this.group === "type") return this.rubric.types[record.type]?.label ?? record.type;
    if (this.family) {
      const member = record.entities.find((e) => this.archive.familyOf.get(e.toLowerCase()) === this.family.name);
      return member ?? "Other mentions";
    }
    const q = this.query.toLowerCase();
    return record.entities.find((e) => e.toLowerCase().includes(q)) ?? record.entities[0] ?? "Other";
  }

  drawMap(container, results) {
    const shown = results.slice(0, MAP_ITEMS);
    if (!shown.length) {
      container.replaceChildren(el("p", { class: "msg" }, "No items match these filters."));
      return;
    }
    const groups = new Map();
    for (const r of shown) groups.set(this.groupOf(r), [...(groups.get(this.groupOf(r)) ?? []), r]);
    const nodes = [...groups].map(([name, items]) => ({
      name,
      items,
      value: items.reduce((sum, r) => sum + Math.max(r.relevance, 1), 0),
    }));
    nodes.sort((a, b) => b.value - a.value);

    const width = container.clientWidth || 800;
    const height = Math.round(width < 600 ? width * 1.1 : Math.min(width * 0.5, 520));
    container.style.height = `${height}px`;
    const parts = [];
    for (const g of squarify(nodes, 0, 0, width, height)) {
      const header = g.h > 60 && g.w > 70 ? 22 : 0;
      if (header) {
        parts.push(
          el(
            "div",
            { class: "grp", style: { left: `${g.x + 2}px`, top: `${g.y}px`, width: `${g.w - 4}px` } },
            `${g.node.name} · ${g.node.items.length}`
          )
        );
      }
      const cells = g.node.items.map((r) => ({ record: r, value: Math.max(r.relevance, 1) }));
      for (const t of squarify(cells, g.x + 2, g.y + header + 2, g.w - 4, g.h - header - 4)) {
        const r = t.node.record;
        const w = t.w - 2;
        const h = t.h - 2;
        const showTitle = w >= 60 && h >= 34;
        parts.push(
          el(
            "button",
            {
              class: "tile",
              "data-key": r.key,
              "data-h": r.horizon,
              style: { left: `${t.x + 1}px`, top: `${t.y + 1}px`, width: `${w}px`, height: `${h}px` },
              "aria-label": `${r.short_name}, ${formatDate(r.edition_id)}, relevance ${round(r.relevance)}`,
            },
            showTitle && el("span", { class: "t", style: { "font-size": "13px", "-webkit-line-clamp": "3" } }, r.short_name),
            h >= 52 && w >= 50 && el("span", { class: "s" }, round(r.relevance))
          )
        );
      }
    }
    container.replaceChildren(...parts);
    container.parentElement.querySelector(".map-note")?.remove();
    if (results.length > MAP_ITEMS) {
      const note = `The map shows the ${MAP_ITEMS} most relevant; the list has them all.`;
      container.after(el("p", { class: "note map-note" }, note));
    }
  }

  monthList(results) {
    const byMonth = new Map();
    for (const r of [...results].sort((a, b) => b.edition_id.localeCompare(a.edition_id) || b.relevance - a.relevance)) {
      const month = monthLabel(r.edition_id);
      byMonth.set(month, [...(byMonth.get(month) ?? []), r]);
    }
    return el(
      "div",
      { class: "months" },
      ...[...byMonth].map(([month, records]) =>
        el(
          "section",
          {},
          el("h3", { class: "k" }, month),
          el(
            "ol",
            { class: "rk" },
            ...records.map((r) =>
              el(
                "li",
                {},
                el(
                  "button",
                  { "data-key": r.key, "data-h": r.horizon },
                  el("span", { class: "n" }, formatDate(r.edition_id, false)),
                  el(
                    "span",
                    {},
                    el("span", { class: "tt" }, r.short_name),
                    el("span", { class: "mm" }, `${this.rubric.types[r.type]?.label ?? r.type} · ${r.horizon} · ${r.org}`)
                  ),
                  el(
                    "span",
                    { class: "sc" },
                    el("span", { class: "bar" }, el("i", { style: { width: `${r.relevance}%` } })),
                    round(r.relevance)
                  )
                )
              )
            )
          )
        )
      )
    );
  }

  /** Items of earlier editions that share an entity with this one, newest first. */
  earlier(record) {
    const names = new Set(record.entities.map((e) => e.toLowerCase()));
    if (!names.size) return [];
    return this.archive.records
      .filter(
        (r) => r.id !== record.id && r.edition_id < record.edition_id && r.entities.some((e) => names.has(e.toLowerCase()))
      )
      .sort((a, b) => b.edition_id.localeCompare(a.edition_id) || b.relevance - a.relevance)
      .slice(0, EARLIER);
  }

  async show(editionId, id, open) {
    const record = this.archive.byKey.get(`${editionId}/${id}`);
    if (!record) return;
    if (!this.editions.has(editionId)) this.editions.set(editionId, getJSON(`data/editions/${editionId}.json`));
    const edition = await this.editions.get(editionId);
    const item = edition.items.find((i) => i.id === id);
    if (!item) return;

    const earlier = this.earlier(record);
    const extra = earlier.length
      ? [
          el("b", { class: "earlier-title" }, "Earlier on the map"),
          el(
            "ul",
            { class: "src earlier" },
            ...earlier.map((r) =>
              el(
                "li",
                {},
                el("a", { href: `?d=${r.edition_id}&item=${encodeURIComponent(r.id)}` }, r.short_name),
                el("span", { class: "w8" }, ` · ${formatDate(r.edition_id, false)}`)
              )
            )
          ),
        ]
      : [];
    const detail = $("det");
    renderDetail(detail, item, {
      rubric: this.rubric,
      weights: edition.weights,
      when: `${item.date_label} · edition of ${formatDate(editionId)}`,
      extra,
    });
    if (open) {
      detail.classList.add("open");
      history.replaceState(null, "", this.url({ d: editionId, item: id }));
    }
  }
}

/** The search view for ?q=, replacing the map. */
export async function openSearch(manifest, rubric, params) {
  const archive = await loadArchive(manifest);
  const view = new SearchView(manifest, rubric, archive, params);
  view.render({ d: params.get("d"), item: params.get("item") });
  $("det").addEventListener("click", (e) => {
    if (e.target.closest(".x")) $("det").classList.remove("open");
  });
  addEventListener("keydown", (e) => {
    if (e.key === "Escape") $("det").classList.remove("open");
  });
  attachSuggestions(manifest);
  return view;
}
