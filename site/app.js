// The map: one edition (?d=YYYY-MM-DD, the latest by default) or the week that ends on it
// (?view=week), as a treemap with filters, detail and ranking, plus the edition navigation.
// All text from the data goes in through text nodes (el() below), never as HTML.

import { addDays, formatDate, formatRange, topLine } from "./format.js";
import { squarify } from "./treemap.js";

const HORIZONS = ["H1", "H2", "H3"];
const WEEK_DAYS = 7;
// Like edition.max_items in config/pipeline.yaml: more tiles than this can't be read.
const WEEK_ITEMS = 30;
const CALENDAR_DAYS = 28;
const $ = (id) => document.getElementById(id);

/** Create an element. Children can be nodes or strings; strings become text nodes. */
function el(tag, attrs = {}, ...children) {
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

const swatch = (horizon) => el("span", { class: "sw", "data-h": horizon, "aria-hidden": "true" });
const isWebUrl = (url) => /^https?:\/\//i.test(url);
const round = (n) => String(Math.round(n));

async function getJSON(url) {
  const response = await fetch(url, { cache: "no-cache" });
  if (!response.ok) throw new Error(`${url}: HTTP ${response.status}`);
  return response.json();
}

function showMessage(...content) {
  $("box").replaceChildren(el("p", { class: "msg" }, ...content));
}

/** A shareable address for an edition, a view and optionally an item. */
function pageUrl({ d, view, item }) {
  const params = new URLSearchParams();
  if (d) params.set("d", d);
  if (view === "week") params.set("view", "week");
  if (item) params.set("item", item);
  const query = params.toString();
  return query ? `?${query}` : "./";
}

/** Day / Week tabs, previous and next arrows (and the ← → keys), and the calendar strip. */
function renderNav(manifest, id, view) {
  const ids = manifest.editions.map((e) => e.edition_id);
  const position = ids.indexOf(id);
  const older = ids[position + 1];
  const newer = ids[position - 1];
  const latest = position === 0;

  $("views").replaceChildren(
    ...[
      ["day", "Day"],
      ["week", "Week"],
    ].map(([name, label]) =>
      el(
        "a",
        { href: pageUrl({ d: latest ? null : id, view: name }), "aria-current": view === name ? "page" : null },
        label
      )
    )
  );

  const arrow = (link, target, text) => {
    link.replaceChildren(text);
    if (target) {
      link.setAttribute("href", pageUrl({ d: target, view }));
      link.removeAttribute("aria-disabled");
    } else {
      link.removeAttribute("href");
      link.setAttribute("aria-disabled", "true");
    }
  };
  arrow($("prev"), older, older ? `← ${formatDate(older, false)}` : "←");
  arrow($("next"), newer, newer ? `${formatDate(newer, false)} →` : "→");

  const strip = manifest.editions.slice(0, CALENDAR_DAYS).reverse();
  const top = Math.max(1, ...strip.map((e) => e.relevance || 0));
  $("cal").replaceChildren(
    ...strip.map((e) =>
      el(
        "li",
        {},
        el("a", {
          href: pageUrl({ d: e.edition_id, view }),
          "data-h": e.horizon,
          style: { "--level": String(0.35 + 0.65 * ((e.relevance || 0) / top)) },
          title: `${formatDate(e.edition_id)}: ${e.items} ${e.items === 1 ? "item" : "items"}`,
          "aria-label": `${formatDate(e.edition_id)}, ${e.items} ${e.items === 1 ? "item" : "items"}`,
          "aria-current": e.edition_id === id ? "page" : null,
        })
      )
    )
  );
  $("editions").hidden = false;

  addEventListener("keydown", (e) => {
    if (e.altKey || e.ctrlKey || e.metaKey || e.target.closest?.("input, textarea, select")) return;
    if (e.key === "ArrowLeft" && older) location.href = pageUrl({ d: older, view });
    if (e.key === "ArrowRight" && newer) location.href = pageUrl({ d: newer, view });
  });
}

/** The editions of the week that ends on `id`, merged: each item once, at its highest relevance. */
async function loadWeek(manifest, id) {
  const first = addDays(id, 1 - WEEK_DAYS);
  const ids = manifest.editions.map((e) => e.edition_id).filter((d) => d >= first && d <= id);
  const editions = await Promise.all(ids.map((d) => getJSON(`data/editions/${d}.json`)));
  const merged = [];
  const byKey = new Map();
  for (const edition of editions) {
    for (const item of edition.items) {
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
  constructor(edition, rubric, { number, view }) {
    this.edition = edition;
    this.rubric = rubric;
    this.number = number;
    this.view = view;
    this.items = edition.items.map((item) => ({ ...item, s: item.relevance }));
    this.horizonOn = Object.fromEntries(HORIZONS.map((h) => [h, true]));
    this.typeOn = Object.fromEntries(Object.keys(rubric.types).map((t) => [t, true]));
    this.selected = null;
    this.box = $("box");
    this.detail = $("det");
    this.tip = $("tip");
  }

  horizonLabel(h) {
    return `${h} · ${this.rubric.horizons[h].label}`;
  }

  typeLabel(t) {
    return this.rubric.types[t]?.label ?? t;
  }

  visible() {
    return this.items
      .filter((i) => this.horizonOn[i.horizon] && this.typeOn[i.type])
      .sort((a, b) => b.s - a.s);
  }

  render(requestedItem) {
    const { edition } = this;
    const when = formatDate(edition.edition_id);
    document.title = this.view === "week" ? `AI News Map · Week to ${when}` : `AI News Map · ${when}`;
    $("json").setAttribute("href", `data/editions/${edition.edition_id}.json`);
    this.renderHeader();
    this.renderControls();
    this.renderRubric();
    if (edition.note) $("note").append(" ", edition.note);
    this.bindEvents();

    this.draw();
    this.renderRanking();
    const first = this.visible()[0];
    if (requestedItem && this.items.some((i) => i.id === requestedItem)) this.show(requestedItem, true);
    else if (first) this.show(first.id, false);
    new ResizeObserver(() => this.draw()).observe(this.box);
  }

  renderHeader() {
    const { edition, items } = this;
    const ranked = [...items].sort((a, b) => b.s - a.s);
    const covers = formatRange(edition.window.from, edition.window.to);
    const top = topLine(ranked.slice(0, 3).map((i) => i.short_name));
    const days = edition.days === 1 ? "1 edition" : `${edition.days} editions`;
    const heading =
      this.view === "week"
        ? `Week to ${formatDate(edition.edition_id)} · ${days} · covers ${covers}.`
        : `Edition ${this.number} · ${formatDate(edition.edition_id)} · covers ${covers}.`;
    const shown =
      this.view === "week" && edition.total > items.length
        ? ` The ${items.length} most relevant of ${edition.total} items.`
        : "";
    $("lede").replaceChildren(
      el("span", { class: "ed" }, heading),
      " ",
      top || (this.view === "week" ? "No items this week." : "No items in this edition."),
      shown
    );
    $("figs").replaceChildren(
      el("li", {}, el("b", {}, String(items.length)), el("span", {}, items.length === 1 ? "item" : "items")),
      ...HORIZONS.map((h) =>
        el(
          "li",
          {},
          el("b", {}, String(items.filter((i) => i.horizon === h).length)),
          swatch(h),
          el("span", {}, this.rubric.horizons[h].label.toLowerCase())
        )
      )
    );
  }

  renderControls() {
    const horizonChips = HORIZONS.map((h) =>
      el("button", { class: "chip", "data-hz": h, "aria-pressed": String(this.horizonOn[h]) }, swatch(h), this.horizonLabel(h))
    );
    const typeChips = Object.keys(this.rubric.types).map((t) =>
      el("button", { class: "chip", "data-tp": t, "aria-pressed": String(this.typeOn[t]) }, this.typeLabel(t))
    );
    $("ctl").replaceChildren(...horizonChips, el("span", { class: "sep", "aria-hidden": "true" }), ...typeChips);
  }

  renderRubric() {
    const { criteria, penalties, horizons, types } = this.rubric;
    const weights = Object.fromEntries(
      Object.entries(criteria).map(([k, c]) => [k, this.edition.weights[k] ?? c.weight])
    );
    const maxWeight = Math.max(...Object.values(weights));
    $("rub").replaceChildren(
      ...Object.entries(criteria).map(([k, c]) =>
        el(
          "div",
          { class: "w" },
          el("span", {}, el("b", {}, c.label), el("small", {}, c.description)),
          el("span", { class: "bar" }, el("i", { style: { width: `${(weights[k] / maxWeight) * 100}%` } })),
          el("span", {}, `${Math.round(weights[k] * 100)}%`)
        )
      )
    );
    $("pen").replaceChildren(
      ...Object.values(penalties).map((p) => el("li", {}, `−${p.points} · ${p.description}`)),
      el("li", {}, "An item already published in an earlier edition only comes back if it brings something new.")
    );
    $("horizons").replaceChildren(
      ...HORIZONS.map((h) =>
        el("li", {}, swatch(h), el("span", {}, el("b", {}, this.horizonLabel(h)), horizons[h].description))
      )
    );
    $("types").replaceChildren(
      ...Object.values(types).map((t) =>
        el("li", {}, el("span", { class: "sw neutral" }), el("span", {}, el("b", {}, t.label), t.description))
      )
    );
  }

  bindEvents() {
    $("ctl").addEventListener("click", (e) => {
      const chip = e.target.closest("button");
      if (!chip) return;
      if (chip.dataset.hz) this.horizonOn[chip.dataset.hz] = !this.horizonOn[chip.dataset.hz];
      if (chip.dataset.tp) this.typeOn[chip.dataset.tp] = !this.typeOn[chip.dataset.tp];
      this.renderControls();
      this.draw();
      this.renderRanking();
    });
    this.box.addEventListener("click", (e) => {
      const tile = e.target.closest(".tile");
      if (!tile) return;
      this.tip.style.display = "none";
      this.select(tile.dataset.id);
    });
    this.box.addEventListener("pointermove", (e) => this.moveTip(e));
    this.box.addEventListener("pointerleave", () => {
      this.tip.style.display = "none";
    });
    $("rank").addEventListener("click", (e) => {
      const row = e.target.closest("button");
      if (row) this.select(row.dataset.id);
    });
    this.detail.addEventListener("click", (e) => {
      if (e.target.closest(".x")) this.detail.classList.remove("open");
    });
    addEventListener("keydown", (e) => {
      if (e.key === "Escape") this.detail.classList.remove("open");
    });
  }

  draw() {
    const width = this.box.clientWidth;
    if (!width) return;
    const height = Math.round(width < 600 ? width * 1.35 : Math.min(width * 0.62, 660));
    this.box.style.height = `${height}px`;

    const visible = this.visible();
    if (!visible.length) {
      showMessage(
        this.items.length ? "No items match these filters. Turn on a horizon or a type." : "No items in this edition."
      );
      return;
    }

    const groups = Object.keys(this.rubric.types)
      .map((type) => ({ type, items: visible.filter((i) => i.type === type) }))
      .filter((g) => g.items.length)
      .map((g) => ({ ...g, value: g.items.reduce((sum, i) => sum + i.s, 0) }))
      .sort((a, b) => b.value - a.value);

    const nodes = [];
    for (const g of squarify(groups, 0, 0, width, height)) {
      const group = g.node;
      const header = g.h > 70 && g.w > 70 ? 22 : 0;
      if (header) {
        nodes.push(
          el(
            "div",
            { class: "grp", style: { left: `${g.x + 2}px`, top: `${g.y}px`, width: `${g.w - 4}px` } },
            `${this.typeLabel(group.type)} · ${group.items.length}`
          )
        );
      }
      const cells = group.items.map((i) => ({ item: i, value: i.s }));
      for (const t of squarify(cells, g.x + 2, g.y + header + 2, g.w - 4, g.h - header - 4)) {
        nodes.push(this.tile(t.node.item, t));
      }
    }
    this.box.replaceChildren(...nodes);
  }

  tile(item, rect) {
    const w = rect.w - 2;
    const h = rect.h - 2;
    const longestWord = Math.max(...item.short_name.split(/\s+/).map((word) => word.length));
    const fontSize = Math.min(Math.max(13, Math.min(22, Math.sqrt(w * h) / 10)), (w - 18) / (longestWord * 0.57));
    const showTitle = fontSize >= 13 && h >= 40;
    const showScore = h >= 58 && w >= 50;
    const lines = Math.max(1, Math.floor((h - 16 - (showScore ? 20 : 0)) / (fontSize * 1.15)));
    return el(
      "button",
      {
        class: this.selected === item.id ? "tile on" : "tile",
        "data-id": item.id,
        "data-h": item.horizon,
        style: { left: `${rect.x + 1}px`, top: `${rect.y + 1}px`, width: `${w}px`, height: `${h}px` },
        "aria-label": `${item.short_name}, ${this.horizonLabel(item.horizon)}, relevance ${round(item.s)}`,
      },
      showTitle &&
        el(
          "span",
          { class: "t", style: { "font-size": `${fontSize}px`, "-webkit-line-clamp": String(lines) } },
          item.short_name
        ),
      showScore && el("span", { class: "s" }, round(item.s))
    );
  }

  moveTip(e) {
    const tile = e.target.closest(".tile");
    if (!tile || e.pointerType !== "mouse") {
      this.tip.style.display = "none";
      return;
    }
    const item = this.items.find((i) => i.id === tile.dataset.id);
    this.tip.replaceChildren(
      el("b", {}, item.short_name),
      el("br"),
      `${this.horizonLabel(item.horizon)} · ${round(item.s)}/100`
    );
    this.tip.style.display = "block";
    const x = Math.min(e.clientX + 14, innerWidth - this.tip.offsetWidth - 8);
    const y = Math.min(e.clientY + 14, innerHeight - this.tip.offsetHeight - 8);
    this.tip.style.left = `${x}px`;
    this.tip.style.top = `${y}px`;
  }

  renderRanking() {
    const visible = this.visible();
    if (!visible.length) {
      $("rank").replaceChildren(el("li", { class: "msg" }, "Nothing to rank."));
      return;
    }
    $("rank").replaceChildren(
      ...visible.map((item, n) =>
        el(
          "li",
          {},
          el(
            "button",
            { "data-id": item.id, "data-h": item.horizon },
            el("span", { class: "n" }, String(n + 1)),
            el(
              "span",
              {},
              el("span", { class: "tt" }, item.short_name),
              el(
                "span",
                { class: "mm" },
                `${this.typeLabel(item.type)} · ${this.horizonLabel(item.horizon)} · ${this.when(item)}`
              )
            ),
            el(
              "span",
              { class: "sc" },
              el("span", { class: "bar" }, el("i", { style: { width: `${item.s}%` } })),
              round(item.s)
            )
          )
        )
      )
    );
  }

  penaltyLabel(points) {
    const entries = Object.values(this.rubric.penalties);
    // Find the combination of rubric penalties that adds up to these points.
    for (let mask = 1; mask < 1 << entries.length; mask++) {
      const chosen = entries.filter((_, i) => mask & (1 << i));
      if (chosen.reduce((sum, p) => sum + p.points, 0) === points) {
        return chosen.map((p) => p.label.toLowerCase()).join(" + ");
      }
    }
    return "";
  }

  /** A tile or ranking row was chosen by the reader: show it and make the URL shareable. */
  select(id) {
    this.show(id, true);
    history.replaceState(null, "", pageUrl({ d: this.edition.edition_id, view: this.view, item: id }));
  }

  /** Date, and in the Week view on how many days the item was on the map. */
  when(item) {
    if (this.view !== "week") return item.date_label;
    return `${item.date_label} · seen on ${item.seen === 1 ? "1 day" : `${item.seen} days`}`;
  }

  show(id, open) {
    const item = this.items.find((i) => i.id === id);
    if (!item) return;
    this.selected = id;
    for (const tile of this.box.querySelectorAll(".tile")) tile.classList.toggle("on", tile.dataset.id === id);

    const { criteria } = this.rubric;
    const breakdown = Object.entries(criteria).flatMap(([k, c]) => [
      el("span", {}, c.label, " ", el("span", { class: "w8" }, `${Math.round(this.edition.weights[k] * 100)}%`)),
      el("span", { class: "bar" }, el("i", { style: { width: `${item.scores[k]}%` } })),
      el("span", { class: "v" }, String(item.scores[k])),
    ]);
    if (item.penalty) {
      breakdown.push(
        el("span", {}, "Penalty"),
        el("span", { class: "w8" }, this.penaltyLabel(item.penalty)),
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

    this.detail.replaceChildren(
      el("button", { class: "x", "aria-label": "Close" }, "×"),
      el("p", { class: "meta" }, `${this.typeLabel(item.type)} · ${item.org} · ${this.when(item)}`),
      el("h3", {}, item.title),
      el(
        "div",
        { class: "tags" },
        el("span", { class: "tag hz" }, swatch(item.horizon), this.horizonLabel(item.horizon)),
        ...item.tags.map((t) => el("span", { class: "tag" }, t))
      ),
      el("p", {}, item.summary),
      el("p", { class: "why" }, el("b", {}, "Why it matters."), " ", item.why),
      el("p", { class: "score" }, el("span", { class: "big" }, round(item.s)), " ", el("span", {}, "/ 100 relevance")),
      el("div", { class: "bd" }, ...breakdown),
      el("b", {}, "Sources"),
      el("ul", { class: "src" }, ...sources)
    );
    if (open) this.detail.classList.add("open");
  }
}

async function main() {
  const params = new URLSearchParams(location.search);
  try {
    const [manifest, rubric] = await Promise.all([getJSON("data/editions.json"), getJSON("data/rubric.json")]);
    const ids = manifest.editions.map((e) => e.edition_id);
    if (!ids.length) {
      showMessage("No editions published yet.");
      return;
    }
    const requested = params.get("d");
    if (requested && !ids.includes(requested)) {
      showMessage("There's no edition for that date. ", el("a", { href: "./" }, "See the latest edition"), ".");
      return;
    }
    const id = requested || ids[0];
    const view = params.get("view") === "week" ? "week" : "day";
    renderNav(manifest, id, view);
    const edition = view === "week" ? await loadWeek(manifest, id) : await getJSON(`data/editions/${id}.json`);
    const map = new MapView(edition, rubric, { number: ids.length - 1 - ids.indexOf(id), view });
    map.render(params.get("item"));
  } catch (error) {
    console.error(error);
    showMessage("The map couldn't be loaded. Try again in a few minutes.");
  }
}

main();
