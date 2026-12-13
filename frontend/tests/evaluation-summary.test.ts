import test from 'node:test'
import assert from 'node:assert/strict'
import { abmRecall, evaluationAreas, evaluationHours, evaluationVerdict, ringRecall } from '../src/map/evaluationSummary.ts'

test('evaluation summary has one share per searched area and never decreases with area', () => {
  for (const values of [ringRecall, ...evaluationHours.map(hour => abmRecall[hour])]) {
    assert.equal(values.length, evaluationAreas.length)
    values.forEach((value, index) => {
      assert.ok(value >= 0 && value <= 100)
      if (index) assert.ok(value >= values[index - 1])
    })
  }
})

test('verdict names ABM for narrow searches early and Ring once ABM fades', () => {
  assert.deepEqual([evaluationVerdict(1).narrow, evaluationVerdict(1).wide], ['ABM', 'Ring'])
  assert.deepEqual([evaluationVerdict(24).narrow, evaluationVerdict(24).wide], ['Ring', 'Ring'])
})
