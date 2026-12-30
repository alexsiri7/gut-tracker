import { afterEach, expect, test, vi } from 'vitest'
import { dayAt, stampOf } from './days'

afterEach(() => {
  vi.restoreAllMocks()
})

test('stampOf negates Date.getTimezoneOffset so east of UTC is positive', () => {
  const time = new Date('2026-03-01T12:34:56.789Z')
  const offset = vi.spyOn(Date.prototype, 'getTimezoneOffset')

  offset.mockReturnValue(-120)
  expect(stampOf(time)).toEqual({ at: '2026-03-01T12:34:56.789Z', utc_offset_minutes: 120 })

  offset.mockReturnValue(300)
  expect(stampOf(time)).toEqual({ at: '2026-03-01T12:34:56.789Z', utc_offset_minutes: -300 })

  offset.mockReturnValue(0)
  expect(stampOf(time).utc_offset_minutes).toBe(0)
})

test('dayAt derives the local day on both sides of midnight for positive and negative offsets', () => {
  expect(dayAt('2026-01-01T22:59:59Z', 60)).toBe('2026-01-01')
  expect(dayAt('2026-01-01T23:00:00Z', 60)).toBe('2026-01-02')

  expect(dayAt('2026-01-01T18:29:59Z', 330)).toBe('2026-01-01')
  expect(dayAt('2026-01-01T18:30:00Z', 330)).toBe('2026-01-02')

  expect(dayAt('2026-01-02T01:59:59Z', -120)).toBe('2026-01-01')
  expect(dayAt('2026-01-02T02:00:00Z', -120)).toBe('2026-01-02')
})
