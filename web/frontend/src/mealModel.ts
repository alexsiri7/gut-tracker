import { localMinute } from './days'

export type Portion = 'small' | 'medium' | 'large'

/** What the user can save of a meal. */
export type MealDetails = {
  /** null when the user has not named it. */
  name: string | null
  foods: string[]
  ingredients: string[]
  eaten_at: string
  utc_offset_minutes: number
  /** null when it is not known. */
  portion: Portion | null
  /** Recognised, but not looked at by the user yet. */
  unchecked_foods: string[]
  unchecked_ingredients: string[]
  /** Likely, but a photo cannot show them. They do not count as eaten. */
  unconfirmed_ingredients: string[]
  /** The name or the portion was recognised, and the user has not looked at it yet. */
  unchecked_name_or_portion: boolean
  /** Saved before its photo was recognised, which fills it in later. */
  awaiting_recognition: boolean
  /** What the user removed while awaiting recognition, which does not restore it. */
  removed_items: string[]
}

export type Meal = MealDetails & {
  id: string
  /** How many of its foods are a coffee or a glass of water. The database counts them. */
  coffees: number
  glasses_of_water: number
}

/** A meal saved under another day than the phone's, which Today therefore does not list. */
export type SavedElsewhere = { id: string; day: string }

// The limits of the meals table.
export const MOST_ITEMS = 50
export const RECOGNITION_TIMEOUT = 60_000

/** The list with this text added, unless it is blank or already listed. */
export function withItem(items: string[], text: string): string[] {
  const item = text.trim()
  const listed = items.some((other) => other.toLowerCase() === item.toLowerCase())
  return !item || listed ? items : [...items, item]
}

/** The suggestions that are neither listed nor removed, as many as there is room for. */
export function newItems(suggested: string[], listed: string[], removed: string[]): string[] {
  const known = new Set([...listed, ...removed].map((item) => item.toLowerCase()))
  return suggested
    .filter((item) => !known.has(item.toLowerCase()))
    .slice(0, Math.max(0, MOST_ITEMS - listed.length))
}

/** The meal once the user has looked at what was recognised in it. */
export function accepted(meal: Meal): Meal {
  return {
    ...meal,
    foods: [...meal.foods, ...meal.unchecked_foods],
    ingredients: [...meal.ingredients, ...meal.unchecked_ingredients],
    unchecked_foods: [],
    unchecked_ingredients: [],
    unchecked_name_or_portion: false,
  }
}

export function isUnchecked(meal: Meal): boolean {
  const items = meal.unchecked_foods.length + meal.unchecked_ingredients.length
  return items > 0 || meal.unchecked_name_or_portion
}

/** The request that replaces a saved meal with this one. */
export function mealRequest({ id, coffees: _, glasses_of_water: __, ...details }: Meal) {
  const init: RequestInit = {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(details satisfies MealDetails),
  }
  return [`/api/meals/${id}`, init] as const
}

/** What a photo shows, as the server recognised it. */
export type Dish = Pick<Meal, 'name' | 'portion' | 'foods'> & {
  visible_ingredients: string[]
  hidden_ingredients: string[]
}

/** What the user is editing in the meal form before saving. */
export type MealDraft = {
  name: string
  eaten: string
  foods: string[]
  ingredients: string[]
  portion: Portion | null
  likely: string[]
  /** What the user took out of a list or answered no to. */
  removed: string[]
  /** Text typed in an "Add" field that is not in its list yet. Saving includes it. */
  nextFood: string
  nextIngredient: string
}

function eatenAt(time: Date): Pick<Meal, 'eaten_at' | 'utc_offset_minutes'> {
  return { eaten_at: time.toISOString(), utc_offset_minutes: -time.getTimezoneOffset() }
}

export function emptyMeal(now = new Date()): Meal {
  return {
    id: crypto.randomUUID(),
    name: null,
    foods: [],
    ingredients: [],
    ...eatenAt(now),
    portion: null,
    unchecked_foods: [],
    unchecked_ingredients: [],
    unconfirmed_ingredients: [],
    unchecked_name_or_portion: false,
    awaiting_recognition: false,
    removed_items: [],
    coffees: 0,
    glasses_of_water: 0,
  }
}

export function draftOf(meal: Meal): MealDraft {
  const shown = accepted(meal)
  return {
    name: meal.name ?? '',
    eaten: localMinute(meal.eaten_at),
    foods: shown.foods,
    ingredients: shown.ingredients,
    portion: meal.portion,
    likely: meal.unconfirmed_ingredients,
    removed: meal.removed_items,
    nextFood: '',
    nextIngredient: '',
  }
}

/** Adds what was recognised to what the user has entered by now, as the database does later. */
export function withDish(draft: MealDraft, dish: Dish): MealDraft {
  const listedIngredients = withItem(draft.ingredients, draft.nextIngredient)
  const visible = newItems(dish.visible_ingredients, listedIngredients, draft.removed)
  return {
    ...draft,
    name: draft.name.trim() ? draft.name : (dish.name ?? ''),
    portion: draft.portion ?? dish.portion,
    foods: [
      ...draft.foods,
      ...newItems(dish.foods, withItem(draft.foods, draft.nextFood), draft.removed),
    ],
    ingredients: [...draft.ingredients, ...visible],
    likely: newItems(dish.hidden_ingredients, [...listedIngredients, ...visible], draft.removed),
  }
}

export function questionsOf(draft: MealDraft): string[] {
  return newItems(draft.likely, draft.ingredients, draft.removed)
}

export function detailsToSave(meal: Meal, draft: MealDraft, awaiting: boolean): MealDetails {
  // Unless the user changes it, the time keeps its offset, and so its day, in another time zone.
  const { eaten_at, utc_offset_minutes } =
    draft.eaten === localMinute(meal.eaten_at) ? meal : eatenAt(new Date(draft.eaten))
  const allIngredients = withItem(draft.ingredients, draft.nextIngredient)
  return {
    name: draft.name.trim() || null,
    foods: withItem(draft.foods, draft.nextFood),
    ingredients: allIngredients,
    eaten_at,
    utc_offset_minutes,
    portion: draft.portion,
    unchecked_foods: [],
    unchecked_ingredients: [],
    unconfirmed_ingredients: newItems(questionsOf(draft), allIngredients, []),
    unchecked_name_or_portion: false,
    awaiting_recognition: awaiting,
    removed_items: awaiting ? draft.removed : [],
  }
}
