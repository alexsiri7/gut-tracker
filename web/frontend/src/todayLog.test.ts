import { expect, test } from 'vitest'
import { emptyMeal, type Meal } from './mealModel'
import {
  countOf,
  type Drink,
  entriesNewestFirst,
  latestDrink,
  type Log,
  mealLines,
  mergedLog,
  withoutDrink,
} from './todayLog'
import type { CheckIn } from './weeklyMeasures'

function aMeal(overrides: Partial<Meal> = {}): Meal {
  return { ...emptyMeal(new Date('2026-03-01T12:00:00Z')), ...overrides }
}

function aDrink(overrides: Partial<Drink> = {}): Drink {
  return { id: 'd1', kind: 'coffee', had_at: '2026-03-01T10:00:00Z', ...overrides }
}

test('latestDrink picks the later of a tapped drink and a meal drink, breaking ties to tapped', () => {
  const drink = aDrink({ id: 'c1', had_at: '2026-03-01T09:00:00Z' })
  const earlierMeal = aMeal({ id: 'm1', eaten_at: '2026-03-01T08:00:00Z', coffees: 1 })
  const laterMeal = aMeal({ id: 'm2', eaten_at: '2026-03-01T10:00:00Z', coffees: 1 })
  const tiedMeal = aMeal({ id: 'm3', eaten_at: '2026-03-01T09:00:00Z', coffees: 1 })
  const waterMeal = aMeal({ id: 'm4', eaten_at: '2026-03-01T11:00:00Z', glasses_of_water: 1 })

  expect(latestDrink({ day: '2026-03-01', drinks: [drink], meals: [laterMeal] }, 'coffee')).toEqual({
    type: 'meal',
    meal: laterMeal,
  })
  expect(
    latestDrink({ day: '2026-03-01', drinks: [], meals: [laterMeal, earlierMeal] }, 'coffee'),
  ).toEqual({
    type: 'meal',
    meal: laterMeal,
  })
  expect(latestDrink({ day: '2026-03-01', drinks: [drink], meals: [earlierMeal] }, 'coffee')).toEqual(
    { type: 'drink', drink },
  )
  expect(latestDrink({ day: '2026-03-01', drinks: [drink], meals: [tiedMeal] }, 'coffee')).toEqual({
    type: 'drink',
    drink,
  })
  expect(latestDrink({ day: '2026-03-01', drinks: [drink], meals: [waterMeal] }, 'coffee')).toEqual({
    type: 'drink',
    drink,
  })
  expect(latestDrink({ day: '2026-03-01', drinks: [], meals: [laterMeal] }, 'coffee')).toEqual({
    type: 'meal',
    meal: laterMeal,
  })
  expect(latestDrink({ day: '2026-03-01', drinks: [], meals: [waterMeal] }, 'coffee')).toBeUndefined()
})

test('withoutDrink takes from unchecked foods first and records removal only while awaiting recognition', () => {
  const uncheckedAndChecked = aMeal({
    foods: ['Coffee', 'Toast'],
    unchecked_foods: ['coffee', 'Cake'],
    awaiting_recognition: false,
    removed_items: ['Milk'],
  })
  expect(withoutDrink(uncheckedAndChecked, 'coffee')).toMatchObject({
    foods: ['Coffee', 'Toast'],
    unchecked_foods: ['Cake'],
    removed_items: ['Milk'],
  })

  const awaitingInFoods = aMeal({
    foods: ['Bread', 'WATER'],
    unchecked_foods: [],
    awaiting_recognition: true,
    removed_items: [],
  })
  expect(withoutDrink(awaitingInFoods, 'water')).toMatchObject({
    foods: ['Bread'],
    unchecked_foods: [],
    removed_items: ['Water'],
  })
})

test('countOf includes drinks in meals and handles missing lists', () => {
  expect(countOf(undefined, 'coffee')).toBeUndefined()
  expect(countOf({ day: '2026-03-01' }, 'coffee')).toBeUndefined()

  const log: Log = {
    day: '2026-03-01',
    drinks: [
      aDrink({ id: 'c1', kind: 'coffee' }),
      aDrink({ id: 'w1', kind: 'water' }),
    ],
    meals: [
      aMeal({ id: 'm1', coffees: 2, glasses_of_water: 1 }),
      aMeal({ id: 'm2', coffees: 1, glasses_of_water: 3 }),
    ],
  }
  expect(countOf(log, 'coffee')).toBe(4)
  expect(countOf(log, 'water')).toBe(5)

  expect(countOf({ day: '2026-03-01', drinks: [aDrink({ kind: 'coffee' })] }, 'coffee')).toBe(1)
})

test('mergedLog keeps same-day results on partial failure, never results of another day', () => {
  const yesterdayDrink = aDrink({ id: 'old', had_at: '2026-03-01T10:00:00Z' })
  const yesterdayMeal = aMeal({ id: 'old-m', eaten_at: '2026-03-01T12:00:00Z' })
  const checkIn: CheckIn = {
    week: '2026-02-23',
    day: '2026-03-01',
    measured_at: '2026-03-01T08:00:00Z',
    weight_kg: 70,
    waist_cm: null,
  }
  const shown: Log = {
    day: '2026-03-01',
    drinks: [yesterdayDrink],
    gutChecks: [],
    checkIns: [checkIn],
    meals: [yesterdayMeal],
  }

  expect(mergedLog(shown, '2026-03-01', { drinks: undefined, meals: [] })).toEqual({
    day: '2026-03-01',
    drinks: [yesterdayDrink],
    gutChecks: [],
    checkIns: [checkIn],
    meals: [],
  })
  expect(mergedLog(shown, '2026-03-01', { drinks: [], meals: undefined })).toEqual({
    day: '2026-03-01',
    drinks: [],
    gutChecks: [],
    checkIns: [checkIn],
    meals: [yesterdayMeal],
  })

  expect(
    mergedLog(shown, '2026-03-02', {
      drinks: undefined,
      gutChecks: [],
      checkIns: [checkIn],
      meals: undefined,
    }),
  ).toEqual({
    day: '2026-03-02',
    drinks: undefined,
    gutChecks: [],
    checkIns: [checkIn],
    meals: undefined,
  })
})

test('entriesNewestFirst orders all entry kinds newest first and filters check-ins by day', () => {
  const entries = entriesNewestFirst({
    day: '2026-03-01',
    drinks: [aDrink({ id: 'd1', kind: 'water', had_at: '2026-03-01T09:00:00Z' })],
    gutChecks: [
      {
        id: 'g1',
        checked_at: '2026-03-01T11:00:00Z',
        pain: 1,
        bloating: null,
        urgency: null,
        stool_type: null,
      },
    ],
    checkIns: [
      {
        week: '2026-02-23',
        day: '2026-03-01',
        measured_at: '2026-03-01T08:00:00Z',
        weight_kg: 70,
        waist_cm: null,
      },
      {
        week: '2026-02-16',
        day: '2026-02-22',
        measured_at: '2026-02-22T08:00:00Z',
        weight_kg: 71,
        waist_cm: null,
      },
    ],
    meals: [
      aMeal({
        id: 'm1',
        eaten_at: '2026-03-01T10:00:00Z',
        foods: ['Soup'],
        unchecked_foods: ['Bread'],
        unconfirmed_ingredients: ['Garlic'],
        portion: 'small',
      }),
    ],
  })

  expect(entries.map((entry) => entry.id)).toEqual(['g1', 'm1', 'd1', '2026-02-23'])
  expect(mealLines(entries[1]!.meal!)).toEqual([
    'Soup, Bread',
    'Garlic (unconfirmed)',
    'Portion: small',
    'Not checked',
  ])
})
