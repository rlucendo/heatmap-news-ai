// A treemap where every tile can be read: it shows as many stories as fit with their whole
// name, at least one per group, and folds the rest of each group into a "+N" tile. There is
// no "+1": the story that it would hide takes its place, or if it doesn't fit, two are folded.
// Every tile uses the same scale, so a more relevant story is never clearly smaller.

import { squarify } from "./treemap.js";

const HEAD = 22; // height of a block title
const MIN_FONT = 12;
const LINE = 1.16; // line height of a name, as in styles.css
// Tries of the search for the best map.
const POWERS = [2, 1.75, 1.5, 1.3, 1.15, 1];
const PARTS = [0.3, 0.4, 0.5, 0.6, 0.7, 0.85, 1];
const WAYS = 8;
const FEW_GROUPS = 8; // With more, as in some searches, the last adjustment is made only once.

/** The block of the smallest groups, when there are too many for the screen. */
export const OTHER = "Other";

// Real widths, per pixel of type size. They're measured again once the fonts load.
const FACE = '600 100px "Inter Variable", Inter, system-ui, sans-serif';
let context = null;
let space = 0;
let names = new Map();

function measure(text) {
  context ??= document.createElement("canvas").getContext("2d");
  context.font = FACE;
  return context.measureText(text).width / 100;
}

/** The parts of a name that can't break, with their widths. A word can break after its hyphens. */
function wordsOf(name) {
  if (!names.has(name)) {
    space ||= measure(" ");
    const words = name
      .split(/\s+/)
      .flatMap((part) => part.split(/(?<=-)/).map((text, i) => ({ width: measure(text), glued: i > 0 })));
    names.set(name, { words, longest: Math.max(...words.map((word) => word.width)) });
  }
  return names.get(name);
}

export function forgetWidths() {
  names = new Map();
  space = 0;
}

/** Largest type size at which a name fits without breaking a word, or null. */
function fit(name, w, h) {
  const { words, longest } = wordsOf(name);
  const cap = Math.max(MIN_FONT, Math.floor(Math.min(26, Math.sqrt(w * h) / 6.5, (w - 18) / longest)));
  for (const score of [true, false]) {
    if (score && w < 44) continue;
    for (let size = cap; size >= MIN_FONT; size--) {
      const line = (w - 18) / size;
      if (longest > line) continue;
      let lines = 1;
      let used = 0;
      for (const word of words) {
        const need = used ? used + (word.glued ? 0 : space) + word.width : word.width;
        if (need > line) {
          lines++;
          used = word.width;
        } else used = need;
      }
      const left = h - 14 - lines * size * LINE - (score ? 19 : 0);
      if (left >= 0) return { size, score, org: score && left >= 18 && w >= 100 };
    }
  }
  return null;
}

/**
 * The stories of each group that go on the map: its first one and the ones over the limit.
 * When that leaves a single one out, there are two ways: with it, or with one less. Every
 * combination is tried, up to a few, starting with the ones that show more stories.
 */
function choose(groups, limit) {
  let ways = [[]];
  for (const { items } of groups) {
    const shown = items.filter((item, n) => n === 0 || item.relevance >= limit);
    let options = [shown];
    if (items.length - shown.length === 1) options = [items, shown.slice(0, -1)].filter((o) => o.length);
    if (ways.length * options.length > WAYS) options = options.slice(0, 1);
    ways = ways.flatMap((way) => options.map((option) => [...way, option]));
  }
  const size = (way) => way.reduce((sum, shown) => sum + shown.length, 0);
  return ways.sort((a, b) => size(b) - size(a));
}

/** One way to share the space, or null as soon as it can't score more than `beat`. */
function layout(groups, chosen, width, height, power, part, beat) {
  // The score is the number of stories shown, minus what makes the map harder to read.
  let score = chosen.reduce((sum, shown) => sum + shown.length, 0);
  if (score <= beat) return null;
  const nodes = groups.map(({ key, items }, n) => {
    const shown = chosen[n];
    const cells = shown.map((item) => ({ item, value: Math.max(item.relevance, 1) ** power }));
    const more = items.length - shown.length;
    if (more) cells.push({ more, value: Math.min(45 ** power * part, cells.at(-1).value * 0.95) });
    const net = cells.reduce((sum, c) => sum + c.value, 0);
    return { key, items, cells, net, value: net };
  });

  // Repeat, so that the block titles don't take area away from the stories.
  let rects = [];
  for (let pass = 0; pass < 4; pass++) {
    nodes.sort((a, b) => b.value - a.value);
    rects = squarify(nodes, 0, 0, width, height);
    if (pass < 3) for (const r of rects) r.node.value = r.node.net * (r.h / Math.max(30, r.h - HEAD - 2));
  }

  const out = { labels: [], tiles: [], more: [], unfit: 0 };
  for (const g of rects) {
    out.labels.push({ key: g.node.key, count: g.node.items.length, x: g.x + 3, y: g.y + 3, w: g.w - 6 });
    if (g.w < 78) score -= 6;
    for (const c of squarify(g.node.cells, g.x, g.y + HEAD, g.w, g.h - HEAD)) {
      const box = { x: c.x + 1, y: c.y + 1, w: c.w - 2, h: c.h - 2 };
      if (c.node.more) {
        if (box.w < 40 || box.h < 32) score -= 6;
        out.more.push({ ...box, key: g.node.key, count: c.node.more });
        continue;
      }
      const text = fit(c.node.item.short_name, box.w, box.h);
      if (!text) {
        out.unfit++;
        score -= 20;
      }
      if (score <= beat) return null;
      out.tiles.push({
        ...box,
        item: c.node.item,
        font: text?.size ?? 11,
        showScore: !!text?.score,
        showOrg: !!text?.org,
      });
    }
  }

  // Titles and gaps can still leave a tile smaller than a less relevant one.
  const sizes = out.tiles.map((t) => [t.item.relevance, t.w * t.h]);
  for (const [relevance, area] of sizes) {
    if (sizes.some(([other, larger]) => relevance > other + 1 && area < larger * 0.95)) score -= 6;
  }
  return score > beat ? { ...out, score, chosen, power } : null;
}

/** Some stories more or less in one group, again and again, while the map gets better. */
function polish(groups, best, width, height) {
  for (let better = best; better; ) {
    best = better;
    better = null;
    groups.forEach(({ items }, n) => {
      for (const change of [5, 4, 3, 2, 1, -1, -2]) {
        const size = best.chosen[n].length + change;
        if (size < 1 || size > items.length || size === items.length - 1) continue;
        const chosen = best.chosen.with(n, items.slice(0, size));
        for (const part of PARTS) {
          better = layout(groups, chosen, width, height, best.power, part, (better ?? best).score) ?? better;
        }
      }
    });
  }
  return best;
}

/** The best layout for these groups. */
function fitGroups(sorted, groups, width, height) {
  let best = null;
  // The power exaggerates the differences: the highest one that shows about as many stories wins.
  POWERS.forEach((power, n) => {
    const handicap = 0.6 * n;
    let map = null;
    for (let count = sorted.length; count >= 1; count--) {
      const limit = count === sorted.length ? 0 : sorted[count - 1].relevance;
      // With fewer stories this power can't do better. Besides the ones over the limit, a group
      // can show two: its first one, and the last one if it's the only one left.
      if (map && count + 2 * groups.length <= map.score) break;
      for (const chosen of choose(groups, limit)) {
        for (const part of PARTS) {
          map = layout(groups, chosen, width, height, power, part, map ? map.score : -Infinity) ?? map;
          // With every story on the map there is no "+N" tile to size.
          if (count === sorted.length) break;
        }
      }
    }
    if (groups.length <= FEW_GROUPS) map = polish(groups, map, width, height);
    if (!best || map.score - handicap > best.score) best = { ...map, score: map.score - handicap };
  });
  return groups.length <= FEW_GROUPS ? best : polish(groups, best, width, height);
}

/**
 * @param {Array<object>} items - They need short_name and relevance.
 * @param {(item: object) => string} groupOf - The block of an item: its type, its horizon, its entity.
 * @returns {{labels: object[], tiles: object[], more: object[]}} Boxes in pixels.
 */
export function fitMap(items, groupOf, width, height) {
  if (!items.length) return { labels: [], tiles: [], more: [] };
  const sorted = [...items].sort((a, b) => b.relevance - a.relevance);
  let groups = [...Map.groupBy(sorted, groupOf)].map(([key, list]) => ({ key, items: list }));
  let map = fitGroups(sorted, groups, width, height);
  // Every group shows at least one story. When there are too many groups for that, the ones
  // with the least relevant stories share a block.
  while (map.unfit && groups.length > 1) {
    const kept = groups.filter((g) => g.key !== OTHER).slice(0, Math.floor(groups.length * 0.8) - 1);
    const keys = new Set(kept.map((g) => g.key));
    const rest = sorted.filter((item) => !keys.has(groupOf(item)));
    groups = [...kept, { key: OTHER, items: rest }];
    map = fitGroups(sorted, groups, width, height);
  }
  return map;
}
