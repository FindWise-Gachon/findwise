import { test } from 'node:test'
import assert from 'node:assert/strict'
import { formatClockInput, isClock } from '../src/map/clockInput.ts'

test('inserts the colon while typing digits', () => {
  assert.equal(formatClockInput('1'), '1')
  assert.equal(formatClockInput('10', '1'), '10:')
  assert.equal(formatClockInput('10:3', '10:'), '10:3')
  assert.equal(formatClockInput('1030'), '10:30')
  assert.equal(formatClockInput('10:305', '10:30'), '10:30')
})

test('pads single-digit hours', () => {
  assert.equal(formatClockInput('9', ''), '09:')
  assert.equal(formatClockInput('930'), '09:30')
  assert.equal(formatClockInput('9:', '9'), '09:')
})

test('does not re-add the colon while deleting', () => {
  assert.equal(formatClockInput('10', '10:'), '10')
  assert.equal(formatClockInput('1', '10'), '1')
})

test('accepts only complete 24-hour times', () => {
  assert.ok(isClock('00:00'))
  assert.ok(isClock('23:59'))
  assert.ok(!isClock('24:00'))
  assert.ok(!isClock('10:6'))
  assert.ok(!isClock('10:'))
})

test('keeps hours and minutes in range', () => {
  assert.equal(formatClockInput('25'), '02:5')
  assert.equal(formatClockInput('017'), '01:')
  assert.equal(formatClockInput('2359'), '23:59')
  assert.equal(formatClockInput('0174'), '01:')
})
