// Squarified treemap layout (Bruls, Huizing and van Wijk, 2000).

/**
 * Lay out nodes inside a rectangle so that each area is proportional to its value.
 *
 * @param {Array<{value: number}>} nodes - Sorted by value, largest first, for the best aspect ratios.
 * @param {number} x
 * @param {number} y
 * @param {number} width
 * @param {number} height
 * @returns {Array<{node: object, x: number, y: number, w: number, h: number}>}
 */
export function squarify(nodes, x, y, width, height) {
  const out = [];
  const total = nodes.reduce((sum, n) => sum + n.value, 0);
  if (!total || width <= 0 || height <= 0) return out;

  const scale = (width * height) / total;
  const cells = nodes.filter((n) => n.value > 0).map((node) => ({ node, area: node.value * scale }));
  let w = width;
  let h = height;

  // Worst aspect ratio of a row laid along a side of length `side`.
  const worst = (row, side) => {
    const sum = row.reduce((a, c) => a + c.area, 0);
    const max = Math.max(...row.map((c) => c.area));
    const min = Math.min(...row.map((c) => c.area));
    return Math.max((side * side * max) / (sum * sum), (sum * sum) / (side * side * min));
  };

  const place = (row) => {
    const sum = row.reduce((a, c) => a + c.area, 0);
    if (w >= h) {
      const colWidth = sum / h;
      let cy = y;
      for (const c of row) {
        const ch = c.area / colWidth;
        out.push({ node: c.node, x, y: cy, w: colWidth, h: ch });
        cy += ch;
      }
      x += colWidth;
      w -= colWidth;
    } else {
      const rowHeight = sum / w;
      let cx = x;
      for (const c of row) {
        const cw = c.area / rowHeight;
        out.push({ node: c.node, x: cx, y, w: cw, h: rowHeight });
        cx += cw;
      }
      y += rowHeight;
      h -= rowHeight;
    }
  };

  let row = [];
  let i = 0;
  while (i < cells.length) {
    const side = Math.min(w, h);
    if (!row.length || worst([...row, cells[i]], side) <= worst(row, side)) {
      row.push(cells[i]);
      i++;
    } else {
      place(row);
      row = [];
    }
  }
  if (row.length) place(row);
  return out;
}
