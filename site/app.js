// The map: one day (?d=YYYY-MM-DD, the latest by default), with its edition and the recent
// stories of the ones before (see pipeline/panel.py), or the week that ends on it
// (?view=week), with filters, detail and ranking, plus the edition navigation.
// All text from the data goes in through text nodes (el() below), never as HTML.

import { focusFilter, readFilters, renderChoice, renderFilters } from "./controls.js";
import { addEarlier } from "./detail.js";
import { $, el, getJSON, pageUrl, plural, round } from "./dom.js";
import { addDays, formatDate, formatRange, formatTime, formatWeekday } from "./format.js";
import { filtersChanged, onBack, storyClosed, storyOpened } from "./history.js";
import { horizonLabel, typeLabel } from "./labels.js";
import { listOf } from "./list.js";
import { TileMap } from "./map.js";
import { Panel, topTitle } from "./panel.js";
import { renderRubric } from "./rubric.js";

const WEEK_DAYS = 7;
// Like edition.max_items in config/pipeline.yaml: more stories than this can't be read.
const WEEK_ITEMS = 30;
const STRIP_DAYS = 7;

/** The page without a map: a title and what the reader can do. */
function showMessage(title, ...content) {
  $("title").textContent = title;
  $("box").replaceChildren(el("p", { class: "msg" }, ...content));
}

/** Day / Week, the arrows and the strip of days. `state` is what the links keep. */
function renderNav(manifest, id, state) {
  const known = new Map(manifest.editions.map((e) => [e.edition_id, e]));
  const ids = [...known.keys()];
  const latest = ids[0];
  // The latest edition has the plain address, which always shows the one of the day.
  const url = (d, changes = {}) => pageUrl({ ...state, d: d === latest ? null : d, ...changes });

  $("views").replaceChildren(
    ...[
      ["day", "Day"],
      ["week", "Week"],
    ].map(([view, label]) =>
      el("a", { href: url(id, { view }), "aria-current": state.view === view ? "page" : null }, label)
    )
  );

  const position = ids.indexOf(id);
  for (const [name, target, label] of [
    ["prev", ids[position + 1], "Previous edition"],
    ["next", ids[position - 1], "Next edition"],
  ]) {
    const arrow = $(name);
    arrow.setAttribute("aria-label", target ? `${label}, ${formatDate(target, false)}` : label);
    if (target) {
      arrow.setAttribute("href", url(target));
      arrow.removeAttribute("aria-disabled");
    } else {
      arrow.removeAttribute("href");
      arrow.setAttribute("aria-disabled", "true");
    }
  }

  // Seven days that end on the latest edition, or around the one shown if it's older.
  const end = id > addDays(latest, -STRIP_DAYS) ? latest : addDays(id, 3);
  $("cal").replaceChildren(
    ...Array.from({ length: STRIP_DAYS }, (_, i) => {
      const day = addDays(end, i - STRIP_DAYS + 1);
      const edition = known.get(day);
      const text = [formatWeekday(day, "short"), el("b", {}, String(Number(day.slice(8)))), el("i", {})];
      if (!edition) {
        return el(
          "li",
          {},
          el("span", { class: "day none" }, ...text, el("span", { class: "vh" }, ", no edition"))
        );
      }
      const attrs = {
        class: "day",
        href: url(day),
        "data-h": edition.horizon,
        "aria-label": `${formatDate(day)}, ${plural(edition.items, "story", "stories")}`,
        "aria-current": day === id ? "page" : null,
      };
      return el("li", {}, el("a", attrs, ...text));
    })
  );
  $("editions").hidden = false;
}

/** The editions of the week that ends on `id`, merged: each item once, at its highest relevance. */
async function loadWeek(manifest, id) {
  const first = addDays(id, 1 - WEEK_DAYS);
  const ids = manifest.editions.map((e) => e.edition_id).filter((d) => d >= first && d <= id);
  const editions = await Promise.all(ids.map((d) => getJSON(`data/editions/${d}.json`)));
  const merged = [];
  const byKey = new Map();
  for (const edition of editions) {
    for (const item of edition.items.map((i) => ({ ...i, edition_id: edition.edition_id }))) {
      // The same id, or the same main link on another day. Within one edition, two items
      // can share a link (a weekly roundup that covers both), so a link alone isn't enough.
      const byUrl = byKey.get(`url:${item.sources[0]?.url}`);
      const existing =
        byKey.get(`id:${item.id}`) || (byUrl && !byUrl.days.has(edition.edition_id) ? byUrl : undefined);
      if (existing) {
        existing.days.add(edition.edition_id);
        if (item.relevance > existing.item.relevance) existing.item = item;
      } else {
        const entry = { item, days: new Set([edition.edition_id]) };
        merged.push(entry);
        byKey.set(`id:${item.id}`, entry);
        if (!byUrl) byKey.set(`url:${item.sources[0]?.url}`, entry);
      }
    }
  }
  const anchor = editions.find((e) => e.edition_id === id);
  const items = merged
    .map(({ item, days }) => ({ ...item, seen: days.size }))
    .sort((a, b) => b.relevance - a.relevance);
  return {
    ...anchor,
    window: { from: editions.map((e) => e.window.from).sort()[0], to: id },
    note: undefined,
    days: ids.length,
    total: items.length,
    items: items.slice(0, WEEK_ITEMS),
  };
}

class MapView {
  constructor(edition, rubric, manifest, { number, view, params, off }) {
    this.edition = edition;
    this.manifest = manifest;
    this.rubric = rubric;
    this.number = number;
    this.items = [...edition.items].sort((a, b) => b.relevance - a.relevance);
    // The story of a link that no longer has a place on this map.
    this.off = off;
    this.state = { view, ...this.read(params) };
    // In today's edition, what its last update added.
    this.own = edition.items.filter((i) => i.edition_id === edition.edition_id);
    this.isLatest = view === "day" && edition.edition_id === manifest.editions[0]?.edition_id;
    const added = this.own.map((i) => i.added ?? "").sort().at(-1);
    this.lastUpdate = this.isLatest && added ? added : null;
    this.selected = null;
    this.panel = new Panel(rubric, {
      onChoose: (item) => this.select(item.id),
      onClose: () => this.unselect(),
    });
    this.map = new TileMap($("box"), {
      keyOf: (item) => item.id,
      describe: (item) =>
        `${item.short_name}, ${item.org}, ${horizonLabel(rubric, item.horizon)}, relevance ${round(item.relevance)}`,
      hint: (item) => `${horizonLabel(rubric, item.horizon)} · ${round(item.relevance)}/100`,
      isNew: (item) => this.isNew(item),
      onChoose: (item) => this.select(item.id),
      onMore: (group) => this.isolate(group),
    });
  }

  /** The filters and the groups that an address asks for. */
  read(params) {
    return { ...readFilters(params, this.rubric), by: params.get("by") === "horizon" ? "horizon" : "type" };
  }

  find(id) {
    return this.items.find((i) => i.id === id) ?? (this.off?.id === id ? this.off : undefined);
  }

  visible() {
    const { horizon, type } = this.state;
    return this.items.filter((i) => (!horizon || i.horizon === horizon) && (!type || i.type === type));
  }

  render(requestedItem) {
    const { edition } = this;
    $("json").setAttribute("href", `data/editions/${edition.edition_id}.json`);
    this.renderHeading();
    renderRubric(this.rubric, edition.weights);
    $("note").textContent = ["Bigger is more relevant. Color is the horizon.", edition.note].filter(Boolean).join(" ");
    $("under").hidden = false;
    this.bindEvents();

    this.draw();
    if (this.find(requestedItem)) this.show(requestedItem);
  }

  renderHeading() {
    const { edition, items } = this;
    const covers = `covers ${formatRange(edition.window.from, edition.window.to)}`;
    const when = formatDate(edition.edition_id);
    // The year only when it isn't the one of the latest edition.
    const sameYear = edition.edition_id.slice(0, 4) === this.manifest.editions[0].edition_id.slice(0, 4);
    const day = formatDate(edition.edition_id, !sameYear);
    let stories = items.length ? plural(items.length, "story", "stories") : "No stories";
    if (this.state.view === "week") {
      document.title = `AI News Map · Week to ${when}`;
      $("kicker").textContent = `${plural(edition.days, "edition", "editions")} · ${covers}`;
      $("title").textContent = `Week to ${day}`;
      if (edition.total > items.length) stories = `The ${items.length} most relevant of ${edition.total} stories`;
    } else {
      document.title = `AI News Map · ${when}`;
      $("kicker").textContent = `Edition ${this.number} · ${covers}`;
      $("title").textContent = `${formatWeekday(edition.edition_id)}, ${day}`;
    }
    const fresh = items.filter((i) => this.isNew(i)).length;
    // In the morning, how many come from today's edition. After an update, what it added.
    if (this.isLatest && !this.lastUpdate && this.own.length && this.own.length < items.length) {
      stories = `${stories}, ${this.own.length} of them new today`;
    }
    $("lede").replaceChildren(
      `${stories}. `,
      ...(this.lastUpdate
        ? [
            el(
              "span",
              { class: "updated" },
              `Updated at ${formatTime(this.lastUpdate)}: `,
              el("i", { class: "dot" }),
              ` ${fresh} new.`
            ),
            " ",
          ]
        : [])
    );
  }

  bindEvents() {
    $("rank").addEventListener("click", (e) => {
      const row = e.target.closest("button");
      if (row) this.select(row.dataset.id);
    });
    onBack((params) => this.restore(params));
    addEventListener("keydown", (e) => {
      if (e.altKey || e.ctrlKey || e.metaKey || e.target.closest?.("input, textarea, select")) return;
      if (e.key === "ArrowLeft") $("prev").click();
      if (e.key === "ArrowRight") $("next").click();
    });
  }

  /** The address of what is on the page. With a story, it always says the edition. */
  url(item = null) {
    const id = this.edition.edition_id;
    const isLatest = id === this.manifest.editions[0].edition_id;
    return pageUrl({ ...this.state, d: item || !isLatest ? id : null, item });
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
    const item = params.get("item");
    if (this.find(item)) {
      this.show(item);
    } else {
      this.clear();
      this.panel.dismiss();
    }
  }

  /** Navigation, filters, map and list, as the state says. */
  draw() {
    const { rubric, state } = this;
    const visible = this.visible();
    renderNav(this.manifest, this.edition.edition_id, state);
    $("ctl").hidden = !this.items.length;
    renderFilters(rubric, this.items, state, (changes) => this.update(changes));
    const groups = [
      ["type", "Type"],
      ["horizon", "Horizon"],
    ];
    renderChoice($("by"), groups, state.by, (by) => this.update({ by }));
    const label = state.by === "horizon" ? horizonLabel : typeLabel;
    if (visible.length) {
      this.map.draw(visible, { groupOf: (i) => i[state.by], labelOf: (key) => label(rubric, key) });
    } else {
      this.map.message(
        this.items.length ? "No stories here. Choose All to see the rest." : "No stories in this edition."
      );
    }
    this.renderBriefing(visible);
    this.renderRanking(visible);
  }

  /** What's new, the same stories as in the post of the day. The map already says what matters most. */
  renderBriefing(visible) {
    const fresh = visible.filter((i) => i.fresh).sort((a, b) => b.original - a.original);
    if (fresh.length) {
      const top = fresh.slice(0, 3).sort((a, b) => b.relevance - a.relevance);
      this.panel.renderBriefing(this.isLatest ? "New today" : "New that day", visible, top);
    } else {
      this.panel.renderBriefing(`${topTitle(visible.length)}${this.state.view === "week" ? " this week" : ""}`, visible);
    }
  }

  /** A "+N" tile opens its block at full size. If it's already alone on the map, the list has the rest. */
  isolate(group) {
    if (this.state[this.state.by]) {
      $("ranking").scrollIntoView();
      return;
    }
    const changes = { [this.state.by]: group };
    this.update(changes);
    focusFilter(changes);
  }

  renderRanking(visible) {
    $("ranking").hidden = !visible.length;
    $("rank-title").textContent = visible.length === 1 ? "The only story" : `All ${visible.length} stories, ranked`;
    $("rank").replaceChildren(
      listOf(visible, this.rubric, {
        keyOf: (item) => item.id,
        first: (item, n) => String(n + 1),
        isNew: (item) => this.isNew(item),
      })
    );
  }

  /** The reader chose a story: show it and make the address shareable. */
  select(id) {
    this.show(id);
    storyOpened(this.url(id));
  }

  unselect() {
    this.clear();
    storyClosed(this.url());
  }

  clear() {
    this.selected = null;
    this.map.select(null);
  }

  isNew(item) {
    return this.lastUpdate !== null && item.added === this.lastUpdate;
  }

  /** Date, and in the Week view on how many days the story was on the map. */
  when(item) {
    if (this.state.view !== "week") return item.date_label;
    return `${item.date_label} · seen on ${plural(item.seen, "day", "days")}`;
  }

  show(id) {
    const item = this.find(id);
    this.selected = id;
    this.map.select(id);
    this.panel.open(item, { weights: this.edition.weights, when: this.when(item) });
    if (item.follow_up_of) this.addEarlier(item).catch(console.warn);
  }

  /** For news about a story already on the map, links to the editions that told it before. */
  async addEarlier(item) {
    const before = item.edition_id ?? this.edition.edition_id;
    const indexes = await Promise.all((this.manifest.index ?? []).map((file) => getJSON(`data/${file}`)));
    const records = indexes
      .flatMap((index) => index.items)
      .filter((r) => r.id === item.follow_up_of && r.edition_id < before)
      .sort((a, b) => b.edition_id.localeCompare(a.edition_id));
    // The reader may have opened another item while the index was loading.
    if (this.selected === item.id && !$("det").querySelector(".earlier")) addEarlier($("det"), records);
  }
}

/** On phones the search box opens from its icon. */
function bindSearchButton() {
  $("open-search").addEventListener("click", () => {
    const open = $("search").classList.toggle("open");
    $("open-search").setAttribute("aria-expanded", String(open));
    if (open) $("q").focus();
  });
}

/**
 * What the address asks for. The page of an edition has a short one for chats, such as
 * /2026-12-22/#pi-roam: the day is in its HTML and the story after the "#". The usual address
 * takes its place.
 */
function readAddress() {
  const params = new URLSearchParams(location.search);
  const day = document.documentElement.dataset.edition;
  if (day) {
    const [story] = location.hash.match(/(?<=^#)[a-z0-9-]+$/) ?? [];
    params.set("d", day);
    if (story) params.set("item", story);
    history.replaceState(null, "", `?${params}`);
  }
  return params;
}

async function main() {
  const params = readAddress();
  bindSearchButton();
  try {
    const [manifest, rubric] = await Promise.all([getJSON("data/editions.json"), getJSON("data/rubric.json")]);
    const ids = manifest.editions.map((e) => e.edition_id);
    renderRubric(rubric);
    if (!ids.length) {
      showMessage("AI News Map", "No editions published yet.");
      return;
    }
    $("q").addEventListener(
      "focus",
      () => import("./search.js").then(({ attachSuggestions }) => attachSuggestions(manifest)),
      { once: true }
    );
    if (params.has("q")) {
      $("search").classList.add("open");
      $("open-search").setAttribute("aria-expanded", "true");
      renderNav(manifest, ids[0], {});
      $("editions").hidden = true;
      if (!params.get("q").trim()) {
        showMessage("Search", "Type a name or a topic to search the archive.");
        return;
      }
      const { openSearch } = await import("./search.js");
      await openSearch(manifest, rubric, params);
      return;
    }
    const requested = params.get("d");
    if (requested && !ids.includes(requested)) {
      renderNav(manifest, ids[0], {});
      $("editions").hidden = true;
      const link = el("a", { href: "./" }, "See the latest edition");
      showMessage("No edition that day", "There's no edition for that date. ", link, ".");
      return;
    }
    const id = requested || ids[0];
    const view = params.get("view") === "week" ? "week" : "day";
    const edition = view === "week" ? await loadWeek(manifest, id) : await getJSON(`data/panels/${id}.json`);
    const item = params.get("item");
    let off;
    if (item && !edition.items.some((i) => i.id === item)) {
      // A story of that day that isn't relevant enough for its map any more. Links to it still work.
      off = (await getJSON(`data/editions/${id}.json`)).items.find((i) => i.id === item);
    }
    const number = ids.length - 1 - ids.indexOf(id);
    const map = new MapView(edition, rubric, manifest, { number, view, params, off });
    map.render(item);
  } catch (error) {
    console.error(error);
    showMessage("AI News Map", "The map couldn't be loaded. Try again in a few minutes.");
  }
}

main();
