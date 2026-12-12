type Point = [number, number]

export const maxTerrainVertices = 64

function turn(a: Point, b: Point, c: Point) {
  return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
}

function intersects(a: Point, b: Point, c: Point, d: Point) {
  return [0, 1].every(axis => Math.max(a[axis], b[axis]) >= Math.min(c[axis], d[axis]) &&
    Math.max(c[axis], d[axis]) >= Math.min(a[axis], b[axis])) &&
    turn(a, b, c) * turn(a, b, d) <= 0 && turn(c, d, a) * turn(c, d, b) <= 0
}

/** Validate a simple polygon in projected meters before exporting its GeoJSON ring. */
export function validTerrainPolygon(vertices: readonly Point[]) {
  const count = vertices.length
  if (count < 3 || count > maxTerrainVertices || vertices.some(point => !point.every(Number.isFinite))) return false
  let doubleArea = 0
  for (let index = 0; index < count; index++) {
    const point = vertices[index]
    const previous = vertices[(index + count - 1) % count]
    const next = vertices[(index + 1) % count]
    if (Math.hypot(next[0] - point[0], next[1] - point[1]) < 0.1) return false
    if (turn(previous, point, next) === 0 &&
        (previous[0] - point[0]) * (next[0] - point[0]) + (previous[1] - point[1]) * (next[1] - point[1]) > 0) return false
    doubleArea += turn(vertices[0], point, next)
    for (let other = index + 2; other < count; other++) {
      if (index === 0 && other === count - 1) continue
      if (intersects(point, next, vertices[other], vertices[(other + 1) % count])) return false
    }
  }
  return Math.abs(doubleArea) >= 2
}
