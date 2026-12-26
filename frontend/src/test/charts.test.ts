import { expect, it } from 'vitest'
import { niceTicks } from '@/components/charts'
import { readings } from '@/lib/format'

it.each([[36.6, 38.2], [65, 131], [92, 99], [70, 70]])('covers %s to %s with even steps', (low, high) => {
  const ticks = niceTicks(low, high), step = ticks[1] - ticks[0]
  expect(ticks[0]).toBeLessThanOrEqual(low)
  expect(ticks.at(-1)).toBeGreaterThanOrEqual(high)
  expect(ticks.length).toBeLessThanOrEqual(6)
  ticks.slice(1).forEach((tick, i) => expect(tick - ticks[i]).toBeCloseTo(step))
})

it('writes blood pressure as one reading and leaves out what was not measured', () => {
  expect(readings({ diastolic: 76, systolic: 129 })).toEqual([{ label: 'Blood pressure', value: '129/76 mmHg' }])
})

it('shows temperature in degrees Celsius', () => {
  expect(readings({ temperature: 37 })[0].value).toMatch(/°C$/)
})
