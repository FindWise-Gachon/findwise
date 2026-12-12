import assert from 'node:assert/strict'
import test from 'node:test'
import { maxTerrainVertices, validTerrainPolygon } from '../src/map/terrainSketch.ts'

test('accepts concave polygons in either direction and rejects an invalid sketch', () => {
  const concave: [number, number][] = [[100, 100], [130, 100], [115, 110], [130, 130], [100, 130]]
  assert.equal(validTerrainPolygon(concave), true)
  assert.equal(validTerrainPolygon([...concave].reverse()), true)
  assert.equal(validTerrainPolygon(concave.slice(0, 2)), false)
  assert.equal(validTerrainPolygon([[0, 0], [0, 30], [30, 0], [30, 40]]), false)
  assert.equal(validTerrainPolygon([[0, 0], [0, 30], [0, 20], [30, 0]]), false)
  assert.equal(validTerrainPolygon([[0, 0], [0.5, 0], [0, 0.5]]), false)
  assert.equal(validTerrainPolygon([[0, 0], [30, 0], [30, 30], [0, 0]]), false)
  assert.equal(validTerrainPolygon(Array.from({ length: maxTerrainVertices + 1 }, (_, i) => [i, i])), false)
})
