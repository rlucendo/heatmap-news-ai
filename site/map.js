// The map that the editions and the search share: tiles, "+N" tiles, and the floating help.

import { el, round } from "./dom.js";
import { PHONE, fitMap, forgetWidths } from "./mapfit.js";

// Below this a laptop would show too few stories; then the page scrolls a little.
const MIN_HEIGHT = 440;
const BOTTOM = 20;

const px = (r) => ({ left: `${r.x}px`, top: `${r.y}px`, width: `${r.w}px`, ...(r.h && { height: `${r.h}px` }) });

/**
 * Draw the stories in `box`, which has to be as large as `width` and `height`.
 * `attrsOf` gives the attributes of a tile besides its color and place.
 */
export function drawTiles(box, items, { width, height, groupOf, labelOf, attrsOf = () => ({}) }) {
  const map = fitMap(items, groupOf, width, height, labelOf);
  box.replaceChildren(
    ...map.labels.map((g) =>
      el("div", { class: "grp", style: px(g) }, el("b", {}, labelOf(g.key)), " ", el("span", {}, String(g.count)))
    ),
    ...map.tiles.map((t) =>
      el(
        "button",
        { class: "tile", type: "button", "data-h": t.item.horizon, style: px(t), ...attrsOf(t.item) },
        t.showOrg && el("span", { class: "o" }, t.item.org),
        el("span", { class: "t", style: { "font-size": `${t.font}px` } }, t.item.short_name),
        t.showScore && el("span", { class: "s" }, round(t.item.relevance))
      )
    ),
    ...map.more.map((m) =>
      el(
        "button",
        {
          class: "more",
          type: "button",
          "data-more": m.key,
          "aria-label": `${m.count} more in ${labelOf(m.key)}`,
          style: px(m),
        },
        `+${m.count}`
      )
    )
  );
}

export class TileMap {
  /**
   * @param {HTMLElement} box
   * @param {object} options
   * @param {(item: object) => string} options.keyOf - Unique among the items; it goes in data-id.
   * @param {(item: object) => string} options.describe - What a screen reader says of a tile.
   * @param {(item: object) => string} options.hint - Second line of the floating help.
   * @param {(item: object) => boolean} [options.isNew]
   * @param {(item: object) => void} options.onChoose
   * @param {(group: string) => void} options.onMore - A "+N" tile was pressed.
   */
  constructor(box, { keyOf, describe, hint, isNew = () => false, onChoose, onMore }) {
    Object.assign(this, { box, keyOf, describe, hint, isNew, onMore, selected: null, shown: null });
    this.tip = document.getElementById("tip");
    this.items = new Map();
    box.addEventListener("click", (e) => {
      const tile = e.target.closest("button");
      if (!tile) return;
      this.tip.style.display = "none";
      if (tile.dataset.more) onMore(tile.dataset.more);
      else onChoose(this.items.get(tile.dataset.id));
    });
    box.addEventListener("pointermove", (e) => this.moveTip(e));
    box.addEventListener("pointerleave", () => (this.tip.style.display = "none"));

    // Draw again when the space changes (the drawing itself never changes it) and when the
    // fonts load, because the names are measured with them.
    const redraw = () => {
      if (this.shown && String(this.size()) !== this.drawnAt) this.redraw();
    };
    new ResizeObserver(redraw).observe(box);
    addEventListener("resize", redraw);
    const faces = ['600 100px "Inter Variable"', '700 100px "Space Grotesk Variable"'];
    Promise.all(faces.map((face) => document.fonts?.load(face))).then(() => {
      forgetWidths();
      this.redraw();
    });
  }

  /** The whole map fits in the first screen, if the screen is tall enough for it. */
  size() {
    const width = this.box.clientWidth;
    if (width < PHONE) return [width, Math.round(width * 1.36)];
    const free = innerHeight - (this.box.getBoundingClientRect().top + scrollY) - BOTTOM;
    return [width, Math.round(Math.min(width * 0.64, 595, Math.max(free, MIN_HEIGHT)))];
  }

  draw(items, { groupOf, labelOf }) {
    this.shown = { items, groupOf, labelOf };
    this.redraw();
  }

  message(...content) {
    this.shown = null;
    this.box.style.height = "";
    this.box.replaceChildren(el("p", { class: "msg" }, ...content));
  }

  select(key) {
    this.selected = key;
    for (const tile of this.box.querySelectorAll(".tile")) tile.classList.toggle("on", tile.dataset.id === key);
  }

  redraw() {
    if (!this.shown || !this.box.clientWidth) return;
    const { items, groupOf, labelOf } = this.shown;
    const [width, height] = this.size();
    this.drawnAt = String([width, height]);
    this.items = new Map(items.map((item) => [this.keyOf(item), item]));
    const focused = this.box.contains(document.activeElement) && document.activeElement.dataset.id;
    this.box.style.height = `${height}px`;
    drawTiles(this.box, items, { width, height, groupOf, labelOf, attrsOf: (item) => this.attrsOf(item) });
    if (focused) this.box.querySelector(`[data-id="${CSS.escape(focused)}"]`)?.focus({ preventScroll: true });
  }

  attrsOf(item) {
    const key = this.keyOf(item);
    const isNew = this.isNew(item);
    return {
      class: ["tile", this.selected === key && "on", isNew && "new"].filter(Boolean).join(" "),
      "data-id": key,
      "aria-label": `${this.describe(item)}${isNew ? ", new" : ""}`,
    };
  }

  moveTip(e) {
    const item = e.pointerType === "mouse" && this.items.get(e.target.closest(".tile")?.dataset.id);
    if (!item) {
      this.tip.style.display = "none";
      return;
    }
    this.tip.replaceChildren(el("b", {}, item.short_name), el("br"), this.hint(item));
    this.tip.style.display = "block";
    this.tip.style.left = `${Math.min(e.clientX + 14, innerWidth - this.tip.offsetWidth - 8)}px`;
    this.tip.style.top = `${Math.min(e.clientY + 14, innerHeight - this.tip.offsetHeight - 8)}px`;
  }
}
