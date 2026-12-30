import { expect, test } from 'vitest'
import { localMinute } from './days'
import {
  detailsToSave,
  type Dish,
  draftOf,
  emptyMeal,
  type Meal,
  MOST_ITEMS,
  questionsOf,
  withDish,
} from './mealModel'

const DISH: Dish = {
  name: 'Chicken tikka',
  portion: 'medium',
  foods: ['Curry', 'Rice'],
  visible_ingredients: ['Onion'],
  hidden_ingredients: ['Garlic', 'Cream'],
}

function aMeal(overrides: Partial<Meal> = {}): Meal {
  return { ...emptyMeal(new Date('2026-03-01T12:35:42Z')), ...overrides }
}

test('an entered name and portion win over recognised ones', () => {
  const entered = { ...draftOf(aMeal()), name: 'My lunch', portion: 'small' as const }
  expect(withDish(entered, DISH)).toMatchObject({ name: 'My lunch', portion: 'small' })

  const blank = { ...draftOf(aMeal()), name: '   ', portion: null }
  expect(withDish(blank, DISH)).toMatchObject({ name: 'Chicken tikka', portion: 'medium' })
})

test('removed items are not restored', () => {
  const draft = { ...draftOf(aMeal()), removed: ['rice', 'ONION', 'garlic'] }
  const merged = withDish(draft, DISH)
  expect(merged.foods).toEqual(['Curry'])
  expect(merged.ingredients).toEqual([])
  expect(merged.likely).toEqual(['Cream'])
  expect(questionsOf({ ...merged, removed: ['cream'] })).toEqual([])
})

test('items pending in an Add field are not duplicated', () => {
  const draft = {
    ...draftOf(aMeal()),
    foods: ['Bread'],
    nextFood: ' curry ',
    nextIngredient: ' garlic ',
  }
  const merged = withDish(draft, DISH)
  expect(merged.foods).toEqual(['Bread', 'Rice'])
  expect(merged.nextFood).toBe(' curry ')
  expect(merged.ingredients).toEqual(['Onion'])
  expect(merged.likely).toEqual(['Cream'])
  expect(merged.nextIngredient).toBe(' garlic ')

  const saved = detailsToSave(aMeal(), { ...merged, likely: ['Garlic', 'Cream'] }, false)
  expect(saved.foods).toEqual(['Bread', 'Rice', 'curry'])
  expect(saved.ingredients).toEqual(['Onion', 'garlic'])
  expect(saved.unconfirmed_ingredients).toEqual(['Cream'])
})

test('the 50-item limit holds', () => {
  const fortyNineFoods = Array.from({ length: MOST_ITEMS - 1 }, (_, index) => `Food ${index}`)
  const foodsFull = withDish({ ...draftOf(aMeal()), foods: fortyNineFoods, nextFood: 'Naan' }, DISH)
  expect(foodsFull.foods).toHaveLength(MOST_ITEMS - 1)
  expect(detailsToSave(aMeal(), foodsFull, false).foods).toHaveLength(MOST_ITEMS)

  const fortyEightIngredients = Array.from(
    { length: MOST_ITEMS - 2 },
    (_, index) => `Ingredient ${index}`,
  )
  const merged = withDish(
    { ...draftOf(aMeal()), ingredients: fortyEightIngredients },
    { ...DISH, visible_ingredients: ['Onion'], hidden_ingredients: ['Garlic', 'Cream'] },
  )
  expect(merged.ingredients).toHaveLength(MOST_ITEMS - 1)
  expect(merged.likely).toEqual(['Garlic'])

  const savedWithPending = detailsToSave(
    aMeal(),
    { ...merged, nextIngredient: 'Salt' },
    false,
  )
  expect(savedWithPending.ingredients).toHaveLength(MOST_ITEMS)
  expect(savedWithPending.unconfirmed_ingredients).toEqual([])
})

test('hidden ingredients already listed are not asked about', () => {
  const merged = withDish(
    { ...draftOf(aMeal()), ingredients: ['cream'] },
    { ...DISH, visible_ingredients: ['Garlic'], hidden_ingredients: ['Garlic', 'Cream', 'Ghee'] },
  )
  expect(merged.likely).toEqual(['Ghee'])
  expect(questionsOf({ ...merged, ingredients: ['cream', 'Garlic', 'ghee'] })).toEqual([])
})

test('removed_items is kept only while awaiting recognition', () => {
  const meal = aMeal({
    name: 'Soup',
    eaten_at: '2026-01-01T23:15:42Z',
    utc_offset_minutes: 61,
    unchecked_foods: ['Leek'],
    unchecked_ingredients: ['Onion'],
    unchecked_name_or_portion: true,
    removed_items: ['Milk'],
  })
  const draft = draftOf(meal)
  expect(draft.foods).toEqual(['Leek'])
  expect(draft.ingredients).toEqual(['Onion'])

  const whileAwaiting = detailsToSave(meal, draft, true)
  expect(whileAwaiting.awaiting_recognition).toBe(true)
  expect(whileAwaiting.removed_items).toEqual(['Milk'])
  expect(whileAwaiting.unchecked_foods).toEqual([])
  expect(whileAwaiting.unchecked_ingredients).toEqual([])
  expect(whileAwaiting.unchecked_name_or_portion).toBe(false)
  expect(whileAwaiting.eaten_at).toBe('2026-01-01T23:15:42Z')
  expect(whileAwaiting.utc_offset_minutes).toBe(61)

  const afterRecognition = detailsToSave(meal, { ...draft, eaten: localMinute('2026-01-02T08:00:00Z') }, false)
  expect(afterRecognition.awaiting_recognition).toBe(false)
  expect(afterRecognition.removed_items).toEqual([])
  expect(afterRecognition.eaten_at).not.toBe('2026-01-01T23:15:42Z')
})
