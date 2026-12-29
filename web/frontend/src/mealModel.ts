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
