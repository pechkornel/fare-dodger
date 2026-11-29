// Where the toy town may not plant trees: water, roads, rail and houses. Pure functions in
// local metres, no imports, so node --test can run them (tests/js/tree-mask.test.mjs).

// Drawn road width in metres per transportation class. Classes not listed (for example
// "path") block nothing.
export const ROAD_WIDTH_M = {
  motorway: 10, trunk: 10, primary: 8, secondary: 6, tertiary: 6, minor: 4, service: 3,
  track: 3, rail: 3, transit: 3,
};
export const ROAD_CLEARANCE_M = 2;

// Same rule as houses.js: ring of {x, y}, even-odd.
export function pointInRing(x, y, ring) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const a = ring[i], b = ring[j];
    if ((a.y > y) !== (b.y > y) && x < ((b.x - a.x) * (y - a.y)) / (b.y - a.y) + a.x) {
      inside = !inside;
    }
  }
  return inside;
}

function segmentDistance2(px, py, a, b) {
  const dx = b.x - a.x, dy = b.y - a.y;
  const len2 = dx * dx + dy * dy;
  let t = len2 > 0 ? ((px - a.x) * dx + (py - a.y) * dy) / len2 : 0;
  t = Math.max(0, Math.min(1, t));
  const ex = a.x + t * dx - px, ey = a.y + t * dy - py;
  return ex * ex + ey * ey;
}

export class TreeMask {
  constructor(cellM = 32) {
    this.cellM = cellM;
    this.cells = new Map();   // "i,j" -> shapes whose bounding box touches the cell
  }

  // Store `shape` in every cell its bounding box (grown by `pad`) touches.
  insert(shape, x0, y0, x1, y1, pad = 0) {
    const c = this.cellM;
    const i0 = Math.floor((x0 - pad) / c), i1 = Math.floor((x1 + pad) / c);
    const j0 = Math.floor((y0 - pad) / c), j1 = Math.floor((y1 + pad) / c);
    for (let i = i0; i <= i1; i++) {
      for (let j = j0; j <= j1; j++) {
        const key = `${i},${j}`;
        const list = this.cells.get(key);
        if (list) list.push(shape); else this.cells.set(key, [shape]);
      }
    }
  }

  // rings: [outer, ...holes], points {x, y}. A point in a hole is not blocked by this area.
  addArea(rings) {
    const outer = rings[0];
    if (!outer || outer.length < 3) return;
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const v of outer) {
      x0 = Math.min(x0, v.x); y0 = Math.min(y0, v.y);
      x1 = Math.max(x1, v.x); y1 = Math.max(y1, v.y);
    }
    this.insert({ rings }, x0, y0, x1, y1);
  }

  // points: polyline of {x, y}. Classes outside ROAD_WIDTH_M are ignored.
  addLine(points, cls) {
    const width = ROAD_WIDTH_M[cls];
    if (width === undefined) return;
    const reach = width / 2 + ROAD_CLEARANCE_M;
    for (let k = 1; k < points.length; k++) {
      const a = points[k - 1], b = points[k];
      this.insert({ a, b, reach2: reach * reach }, Math.min(a.x, b.x), Math.min(a.y, b.y),
        Math.max(a.x, b.x), Math.max(a.y, b.y), reach);
    }
  }

  blocked(x, y) {
    const list = this.cells.get(`${Math.floor(x / this.cellM)},${Math.floor(y / this.cellM)}`);
    if (!list) return false;
    for (const s of list) {
      if (s.rings) {
        if (pointInRing(x, y, s.rings[0])
            && !s.rings.slice(1).some((hole) => pointInRing(x, y, hole))) return true;
      } else if (segmentDistance2(x, y, s.a, s.b) <= s.reach2) {
        return true;
      }
    }
    return false;
  }
}

// "plant", "outside" (not in the outer ring: another tile's piece may hold it) or "blocked".
export function treeSpot(x, y, ring, holes, mask) {
  if (!pointInRing(x, y, ring)) return "outside";
  if (holes.some((hole) => pointInRing(x, y, hole))) return "blocked";
  return mask.blocked(x, y) ? "blocked" : "plant";
}

// The jittered spot of grid cell (i, j), or null when the cell gets no tree at this density.
// `hash` maps a number to [0, 1). Shared by planting and hasUnseenTreeSpot, so they agree.
export function treeGridSpot(i, j, spacing, density, hash) {
  const h = hash(i * 7919 + j * 104729);
  if (h > density) return null;
  return {
    h,
    x: (i + 0.2 + 0.6 * hash(h * 13 + 1)) * spacing,
    y: (j + 0.2 + 0.6 * hash(h * 17 + 2)) * spacing,
  };
}

// Whether a park (outer `ring` of {x, y}) still has a grid spot that planting could settle:
// inside the ring and not in `seen` (keys "t<i>,<j>"). Cheap: no mask needed.
export function hasUnseenTreeSpot(ring, spacing, density, seen, hash) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const v of ring) {
    x0 = Math.min(x0, v.x); y0 = Math.min(y0, v.y); x1 = Math.max(x1, v.x); y1 = Math.max(y1, v.y);
  }
  for (let i = Math.floor(x0 / spacing); i <= x1 / spacing; i++) {
    for (let j = Math.floor(y0 / spacing); j <= y1 / spacing; j++) {
      if (seen.has(`t${i},${j}`)) continue;
      const spot = treeGridSpot(i, j, spacing, density, hash);
      if (spot && pointInRing(spot.x, spot.y, ring)) return true;
    }
  }
  return false;
}
