// The side panel: the briefing, or the story that the reader chose. On phones the briefing
// stays under the map and the story opens over the page, as a sheet.

import { renderDetail } from "./detail.js";
import { $, HORIZONS, el, round, swatch } from "./dom.js";
import { horizonLabel, typeName } from "./labels.js";

const TOP = 3;
const phone = matchMedia("(max-width: 979px)");

export class Panel {
  /** `onChoose` gets a story of the briefing; `onClose` is called when the reader leaves a story. */
  constructor(rubric, { onChoose, onClose }) {
    Object.assign(this, { rubric, onChoose, onClose, opener: null });
    this.brief = $("brief");
    this.follow = $("follow");
    // A dialog. On phones it opens as modal: the page behind doesn't move or get the focus.
    this.story = $("det");
    this.story.addEventListener("click", (e) => {
      const box = this.story.getBoundingClientRect();
      const outside = e.target === this.story && e.clientY < box.top;
      if (outside || e.target.closest(".x, .back")) this.leave();
    });
    this.story.addEventListener("cancel", (e) => {
      e.preventDefault();
      this.leave();
    });
    addEventListener("keydown", (e) => {
      if (e.key === "Escape" && this.story.open && e.target !== $("q")) this.leave();
    });
    phone.addEventListener("change", () => {
      if (this.story.open) this.place();
    });
  }

  /** The most relevant stories, with why they matter, and how mature the whole set is. */
  renderBriefing(title, items) {
    this.brief.hidden = !items.length;
    const counts = HORIZONS.map((h) => [h, items.filter((i) => i.horizon === h).length]).filter(([, n]) => n);
    this.brief.replaceChildren(
      el("p", { class: "over" }, "Briefing"),
      el("h2", { id: "brief-title" }, title),
      el("ol", { class: "brief" }, ...items.slice(0, TOP).map((item, n) => el("li", {}, this.entry(item, n)))),
      el(
        "div",
        { class: "mix" },
        el("b", {}, "How mature is what's on the map"),
        el(
          "div",
          { class: "stack", "aria-hidden": "true" },
          ...counts.map(([h, n]) => el("i", { "data-h": h, style: { flex: String(n) } }))
        ),
        el(
          "ul",
          {},
          ...counts.map(([h, n]) =>
            el("li", {}, swatch(h), el("b", {}, String(n)), " ", horizonLabel(this.rubric, h).toLowerCase())
          )
        )
      ),
      this.follow
    );
  }

  entry(item, n) {
    const about = [typeName(this.rubric, item.type), item.org, horizonLabel(this.rubric, item.horizon)];
    const button = el(
      "button",
      { type: "button", "data-h": item.horizon },
      el("span", { class: "n" }, String(n + 1)),
      el(
        "span",
        {},
        el("span", { class: "tt" }, item.short_name),
        el("span", { class: "mm" }, about.join(" · ")),
        el("span", { class: "y" }, item.why)
      ),
      el("span", { class: "num" }, round(item.relevance))
    );
    button.onclick = () => this.onChoose(item);
    return button;
  }

  /** Show a story instead of the briefing. The options are the ones of renderDetail(). */
  open(item, options) {
    if (!this.story.open) this.opener = document.activeElement;
    renderDetail(this.story, item, { rubric: this.rubric, ...options });
    this.brief.classList.add("covered");
    this.place();
    this.story.scrollTop = this.story.parentElement.scrollTop = 0;
    // From the list, the panel of a wide screen can be out of sight.
    if (!phone.matches && this.story.getBoundingClientRect().top < 0) this.story.scrollIntoView();
  }

  /** A sheet over the page on phones, and a part of the page on wider screens. */
  place() {
    const modal = this.story.matches(":modal");
    if (this.story.open && modal === phone.matches) return;
    this.story.close();
    if (phone.matches) this.story.showModal();
    else this.story.setAttribute("open", "");
  }

  /** Back to the briefing. */
  close() {
    if (!this.story.open) return;
    this.story.close();
    this.brief.classList.remove("covered");
  }

  /** Back to the briefing, and the keyboard to where the reader chose the story. */
  dismiss() {
    this.close();
    if (this.opener?.isConnected) this.opener.focus({ preventScroll: true });
    this.opener = null;
  }

  leave() {
    this.dismiss();
    this.onClose();
  }
}

/** "Top three", "Top two" or "Top story". */
export const topTitle = (n) => (n >= TOP ? "Top three" : n === 2 ? "Top two" : "Top story");

