// Search over the whole archive: suggestions while typing, alias expansion ("Claude" finds
// Opus, Sonnet, Claude Code...), and results as a summary, a strip of weeks, a treemap and
// a list by month, with filters and a detail that shows what came earlier.
// The archive (index files and entities) loads only when the search is used; an edition
// only when one of its items is opened.

import { focusFilter, readFilters, renderChoice, renderFilters } from "./controls.js";
import { addEarlier } from "./detail.js";
import { $, el, getJSON, plural, round } from "./dom.js";
import { addDays, formatDate } from "./format.js";
import { horizonLabel, typeLabel } from "./labels.js";
import { listOf } from "./list.js";
import { TileMap } from "./map.js";
import { filtersChanged, onBack, storyClosed, storyOpened } from "./history.js";
import { Panel } from "./panel.js";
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
    this.state = this.read(params);
    this.latest = manifest.editions[0]?.edition_id;
    this.editions = new Map();
    ({ family: this.family, results: this.all } = find(archive, this.query));
    this.selected = null;
    this.panel = new Panel(rubric, {
      onChoose: (record) => this.select(record),
      onClose: () => this.unselect(),
    });
    this.map = new TileMap($("box"), {
      keyOf: (record) => record.key,
      describe: (record) =>
        `${record.short_name}, ${formatDate(record.edition_id)}, relevance ${round(record.relevance)}`,
      hint: (record) =>
        `${horizonLabel(rubric, record.horizon)} · ${round(record.relevance)}/100 · ${formatDate(record.edition_id, false)}`,
      onChoose: (record) => this.select(record),
      onMore: (group) => this.isolate(group),
    });
  }

  /** The filters, the period and the groups that an address asks for. */
  read(params) {
    const period = PERIODS.some(([p]) => p === params.get("period")) ? params.get("period") : "all";
    const week = /^\d{4}-\d{2}-\d{2}$/.test(params.get("week") ?? "") ? params.get("week") : null;
    const group = params.get("group") === "type" ? "type" : "entity";
    return { ...readFilters(params, this.rubric), period, week, group };
  }

  label() {
    return this.family ? this.family.name : `“${this.query}”`;
  }

  /** The results of the period and the week, before the filters: what their counts refer to. */
  inPeriod() {
    const { period, week } = this.state;
    const cutoff = period === "all" ? "" : addDays(this.latest, 1 - Number(period));
    return this.all.filter((r) => r.edition_id >= cutoff && (!week || weekOf(r.edition_id) === week));
  }

  filtered(records) {
    const { horizon, type } = this.state;
    return records.filter((r) => (!horizon || r.horizon === horizon) && (!type || r.type === type));
  }

  url(changes = {}) {
    const { horizon, type, period, week, group } = this.state;
    const params = new URLSearchParams({ q: this.query });
    if (horizon) params.set("horizon", horizon);
    if (type) params.set("type", type);
    if (period !== "all") params.set("period", period);
    if (week) params.set("week", week);
    if (group !== "entity") params.set("group", group);
    if (changes.d) params.set("d", changes.d);
    if (changes.item) params.set("item", changes.item);
    return `?${params}`;
  }

  render(requested) {
    document.title = `AI News Map · Search: ${this.query}`;
    $("q").value = this.query;
    $("kicker").textContent = "Search in every edition";
    $("title").textContent = this.label();
    const index = this.manifest.index?.at(-1);
    if (index) {
      $("json").setAttribute("href", `data/${index}`);
      $("json").textContent = "Archive index (JSON)";
    }
    $("rank").addEventListener("click", (e) => {
      const row = e.target.closest("button");
      if (row) this.select(this.archive.byKey.get(row.dataset.id));
    });
    onBack((params) => this.restore(params));
    this.draw();
    const chosen = this.archive.byKey.get(`${requested.d}/${requested.item}`);
    if (chosen) this.show(chosen).catch(console.warn);
  }

  update(changes) {
    Object.assign(this.state, changes);
    this.panel.close();
    this.clear();
    filtersChanged(this.url());
    this.draw();
  }

  /** The reader went back or forward: the page as that address says. */
  restore(params) {
    const before = this.read(params);
    if (Object.keys(before).some((key) => before[key] !== this.state[key])) {
      Object.assign(this.state, before);
      this.draw();
    }
    const chosen = this.archive.byKey.get(`${params.get("d")}/${params.get("item")}`);
    if (chosen) {
      this.show(chosen).catch(console.warn);
    } else {
      this.clear();
      this.panel.dismiss();
    }
  }

  /** Heading, filters, map and list, as the state says. */
  draw() {
    const { rubric, state } = this;
    const found = this.inPeriod();
    const results = this.filtered(found);
    const earliest = found.map((r) => r.edition_id).sort()[0];
    $("lede").textContent = found.length
      ? `${plural(found.length, "story", "stories")} since ${formatDate(earliest, false)}. `
      : "";

    for (const id of ["periods", "ctl", "under"]) $(id).hidden = !this.all.length;
    renderChoice($("periods"), PERIODS, state.period, (period) => this.update({ period, week: null }));
    renderFilters(rubric, found, state, (changes) => this.update(changes));
    this.renderWeeks();
    const groups = [
      ["entity", "Entity"],
      ["type", "Type"],
    ];
    renderChoice($("by"), groups, state.group, (group) => this.update({ group }));

    const extra = results.length > MAP_ITEMS ? ` The map shows the ${MAP_ITEMS} most relevant; the list has them all.` : "";
    $("note").textContent = `Bigger is more relevant. Color is the horizon.${extra}`;
    if (results.length) {
      const byType = state.group === "type";
      this.map.draw(results.slice(0, MAP_ITEMS), {
        groupOf: byType ? (r) => r.type : (r) => this.entityOf(r),
        labelOf: byType ? (type) => typeLabel(rubric, type) : (name) => name,
      });
    } else if (!this.all.length) {
      this.map.message(`Nothing on the map matches ${this.label()}. Try another word.`);
    } else {
      this.map.message(found.length ? "No stories here. Choose All to see the rest." : "No stories in this period.");
    }
    this.renderBriefing(results).catch(console.warn);
    this.renderList(results);
  }

  /** The archive index doesn't say why a story matters: that comes from its edition. */
  async renderBriefing(results) {
    const render = () => this.panel.renderBriefing("Most relevant", results);
    render();
    this.briefed = results;
    const top = await Promise.all(results.slice(0, 3).map((record) => this.itemOf(record)));
    if (this.briefed !== results) return; // The filters changed while the editions loaded.
    results = results.map((record, n) => (top[n] ? { ...record, why: top[n].item.why } : record));
    render();
  }

  /** A "+N" tile shows only its type. An entity isn't a filter, so there the list has the rest. */
  isolate(group) {
    if (this.state.group !== "type" || this.state.type) {
      $("ranking").scrollIntoView();
      return;
    }
    this.update({ type: group });
    focusFilter({ type: group });
  }

  /** The weeks of the archive, by the relevance of what was found. With a single week it says nothing. */
  renderWeeks() {
    const totals = new Map();
    for (const r of this.filtered(this.all)) {
      totals.set(weekOf(r.edition_id), (totals.get(weekOf(r.edition_id)) ?? 0) + r.relevance);
    }
    const last = weekOf(this.latest);
    const first = this.all.length ? weekOf(this.all.map((r) => r.edition_id).sort()[0]) : last;
    const start = first > addDays(last, -7 * (STRIP_WEEKS - 1)) ? first : addDays(last, -7 * (STRIP_WEEKS - 1));
    const shown = [];
    for (let w = start; w <= last; w = addDays(w, 7)) shown.push(w);
    $("weeks").hidden = shown.length < 2;
    const top = Math.max(1, ...totals.values());
    const cells = shown.map((w) => {
      const total = totals.get(w) ?? 0;
      return el(
        "li",
        {},
        el("button", {
          type: "button",
          "data-week": w,
          "aria-pressed": String(this.state.week === w),
          style: { "--level": String(total ? 0.25 + 0.75 * (total / top) : 0) },
          title: `Week of ${formatDate(w)}: relevance ${round(total)}`,
          "aria-label": `Week of ${formatDate(w)}`,
        })
      );
    });
    $("weeks").replaceChildren(
      el("span", { class: "sub" }, "By week"),
      el("ol", {}, ...cells),
      ...(this.state.week ? [el("button", { class: "link", type: "button", "data-week": "" }, "All weeks")] : [])
    );
    $("weeks").onclick = (e) => {
      const button = e.target.closest("button[data-week]");
      if (!button) return;
      const week = button.dataset.week !== this.state.week && button.dataset.week ? button.dataset.week : null;
      this.update({ week, period: "all" });
      $("weeks").querySelector(`[data-week="${button.dataset.week || shown.at(-1)}"]`).focus({ preventScroll: true });
    };
  }

  /** The entity a result is grouped under: one of the family, or one that matches the words. */
  entityOf(record) {
    if (this.family) {
      const member = record.entities.find((e) => this.archive.familyOf.get(e.toLowerCase()) === this.family.name);
      return member ?? "Other mentions";
    }
    const q = this.query.toLowerCase();
    return record.entities.find((e) => e.toLowerCase().includes(q)) ?? record.entities[0] ?? "Other";
  }

  renderList(results) {
    $("ranking").hidden = !results.length;
    $("rank-title").textContent = results.length === 1 ? "The only result" : `All ${results.length} results`;
    const byMonth = Map.groupBy(
      [...results].sort((a, b) => b.edition_id.localeCompare(a.edition_id) || b.relevance - a.relevance),
      (r) => monthLabel(r.edition_id)
    );
    $("rank").replaceChildren(
      ...[...byMonth].flatMap(([month, records]) => [
        el("h3", {}, month),
        listOf(records, this.rubric, {
          keyOf: (r) => r.key,
          first: (r) => formatDate(r.edition_id, false),
          dated: true,
        }),
      ])
    );
  }

  /** Items of earlier editions that share an entity with this one or tell its story, newest first. */
  earlier(record) {
    const names = new Set(record.entities.map((e) => e.toLowerCase()));
    const related = (r) => r.id === record.id || r.entities.some((e) => names.has(e.toLowerCase()));
    return this.archive.records
      .filter((r) => r.edition_id < record.edition_id && related(r))
      .sort((a, b) => b.edition_id.localeCompare(a.edition_id) || b.relevance - a.relevance)
      .slice(0, EARLIER);
  }

  /** The full story of an index record, with its edition. Each edition loads once. */
  async itemOf({ edition_id: editionId, id }) {
    if (!this.editions.has(editionId)) this.editions.set(editionId, getJSON(`data/editions/${editionId}.json`));
    const edition = await this.editions.get(editionId);
    const item = edition.items.find((i) => i.id === id);
    return item && { item, edition };
  }

  /** The reader chose a story: show it and make the address shareable. */
  select(record) {
    storyOpened(this.url({ d: record.edition_id, item: record.id }));
    this.show(record).catch(console.warn);
  }

  unselect() {
    this.clear();
    storyClosed(this.url());
  }

  clear() {
    this.selected = null;
    this.map.select(null);
  }

  async show(record) {
    this.selected = record.key;
    this.map.select(record.key);
    const found = await this.itemOf(record);
    // The reader may have chosen another story, or a filter, while the edition loaded.
    if (!found || this.selected !== record.key) return;
    this.panel.open(found.item, {
      weights: found.edition.weights,
      when: `${found.item.date_label} · edition of ${formatDate(record.edition_id, false)}`,
    });
    addEarlier($("det"), this.earlier(record));
  }
}

/** The search view for ?q=, replacing the map. */
export async function openSearch(manifest, rubric, params) {
  const archive = await loadArchive(manifest);
  const view = new SearchView(manifest, rubric, archive, params);
  view.render({ d: params.get("d"), item: params.get("item") });
  attachSuggestions(manifest);
  return view;
}
