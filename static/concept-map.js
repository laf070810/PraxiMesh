document.querySelectorAll("[data-map]").forEach((board) => {
  "use strict";
  if (!window.ResizeObserver) return;
  const svg = board.querySelector("svg");
  const nodes = new Map();
  const edges = [];
  for (const row of board.querySelectorAll(".map-level")) {
    for (const link of row.querySelectorAll("[data-key]")) {
      const parents = link.dataset.requires.split(" ").filter(Boolean).map((id) => nodes.get(id));
      const node = { link, row, parents, children: [], inputs: [], outputs: [] };
      nodes.set(link.dataset.key, node);
      for (const parent of parents) {
        if (!parent) return;
        parent.children.push(node);
        const line = document.createElementNS(svg.namespaceURI, "path");
        const edge = { parent, node, line };
        parent.outputs.push(edge);
        node.inputs.push(edge);
        edges.push(edge);
      }
    }
  }

  function connected(origin, direction) {
    const result = new Set([origin]);
    for (const node of result) {
      for (const neighbor of node[direction]) result.add(neighbor);
    }
    return result;
  }

  function highlight(origin) {
    const earlier = connected(origin, "parents");
    const later = connected(origin, "children");
    for (const node of nodes.values()) {
      node.link.toggleAttribute("data-highlight", earlier.has(node) || later.has(node));
    }
    for (const { node, parent, line } of edges) {
      line.toggleAttribute("data-highlight", earlier.has(node) || later.has(parent));
    }
  }

  function restore() {
    const link =
      board.querySelector(".map-node:focus, .map-node:hover") ||
      board.querySelector("[aria-current]");
    if (link) highlight(nodes.get(link.dataset.key));
  }

  function textOnly() {
    svg.replaceChildren();
    board.classList.remove("has-lines");
  }

  // Reserve separate positions along a card edge, ordered by the direction of travel.
  function ports(node, wires, start, end) {
    const spacing = Math.min(32, node.width / (wires.length + 1));
    wires.sort((a, b) => (a.side ?? a[end].x) - (b.side ?? b[end].x));
    wires.forEach((wire, index) => {
      wire[start] = node.x + (index - (wires.length - 1) / 2) * spacing;
    });
  }

  function draw() {
    const box = board.getBoundingClientRect();
    if (!box.width) return;
    const tops = new Map();
    let margin = box.width / 2;
    for (const node of nodes.values()) {
      const rect = node.link.getBoundingClientRect();
      // Wrapped rows use the textual prerequisites so lines never cross other cards.
      if (tops.has(node.row) && Math.abs(tops.get(node.row) - rect.top) > 1) {
        return textOnly();
      }
      tops.set(node.row, rect.top);
      node.x = rect.left + rect.width / 2 - box.left;
      node.top = rect.top - box.top;
      node.bottom = rect.bottom - box.top;
      node.width = rect.width;
      margin = Math.min(margin, rect.left - box.left, box.right - rect.right);
    }
    // A direct prerequisite can span intermediate levels. Never share a vertical line
    // with another such connection: they may lead to different concepts.
    const left = [];
    const right = [];
    for (const edge of edges) {
      const { parent, node } = edge;
      if (node.row.previousElementSibling === parent.row) continue;
      const lanes = parent.x + node.x <= box.width ? left : right;
      let lane = lanes.findIndex((bottom) => bottom <= parent.bottom);
      if (lane === -1) lane = lanes.length;
      const inset = 5 + 7 * lane;
      if (inset + 4 > margin) return textOnly();
      lanes[lane] = node.top;
      edge.side = lanes === left ? inset : box.width - inset;
    }
    for (const node of nodes.values()) {
      ports(node, node.inputs, "finishX", "parent");
      ports(node, node.outputs, "startX", "node");
    }
    for (const { parent, node, line, startX, finishX: x, side } of edges) {
      const y = node.top - 4;
      const start = parent.bottom + 3;
      const mid = (start + y) / 2;
      let d = `M ${startX} ${start}`;
      if (side === undefined) {
        d += ` C ${startX} ${mid} ${x} ${mid} ${x} ${y}`;
      } else {
        d += ` C ${startX} ${start + 21} ${side} ${start + 6} ${side} ${start + 24}`;
        d += ` V ${y - 24} C ${side} ${y - 6} ${x} ${y - 21} ${x} ${y}`;
      }
      line.setAttribute("d", d + ` m -4 -5 l 4 5 l 4 -5`);
    }
    if (svg.childElementCount !== edges.length) {
      const lines = document.createDocumentFragment();
      for (const { line } of edges) lines.append(line);
      svg.replaceChildren(lines);
    }
    board.classList.add("has-lines");
  }

  const observer = new ResizeObserver(draw);
  board.addEventListener("mapchange", restore);
  observer.observe(board);
  for (const node of nodes.values()) {
    observer.observe(node.link);
    node.link.addEventListener("pointerenter", () => highlight(node));
    node.link.addEventListener("pointerleave", restore);
    node.link.addEventListener("focus", () => highlight(node));
    node.link.addEventListener("blur", () => requestAnimationFrame(restore));
  }
  restore();
  draw();
});
