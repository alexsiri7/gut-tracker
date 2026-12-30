import { gutCheckLines, type SavedGutCheck } from './gutCheckModel'
import { accepted, isUnchecked, type Meal } from './mealModel'
import { type CheckIn, checkInText } from './weeklyMeasures'

export type Kind = 'coffee' | 'water'
export type Drink = { id: string; kind: Kind; had_at: string }
/**
 * What was logged on one day, and the check-ins of every week, each kind newest first. A kind that
 * never loaded is undefined.
 */
export type Log = {
  day: string
  drinks?: Drink[]
  gutChecks?: SavedGutCheck[]
  checkIns?: CheckIn[]
  meals?: Meal[]
}

export type LatestDrink = { type: 'drink'; drink: Drink } | { type: 'meal'; meal: Meal }
export type Entry = { id: string; time: string; lines: string[]; meal?: Meal }

const NAMES: Record<Kind, string> = { coffee: 'Coffee', water: 'Water' }

function drinksIn(meal: Meal, kind: Kind): number {
  return kind === 'coffee' ? meal.coffees : meal.glasses_of_water
}

/** Keeps earlier results from a partial reload only when they are for the same day. */
export function mergedLog(
  shown: Log | undefined,
  day: string,
  loaded: Omit<Log, 'day'>,
): Log {
  const kept = shown?.day === day ? shown : undefined
  return {
    day,
    drinks: loaded.drinks ?? kept?.drinks,
    gutChecks: loaded.gutChecks ?? kept?.gutChecks,
    checkIns: loaded.checkIns ?? kept?.checkIns,
    meals: loaded.meals ?? kept?.meals,
  }
}

export function countOf(log: Log | undefined, kind: Kind): number | undefined {
  const tapped = log?.drinks?.filter((drink) => drink.kind === kind).length
  if (tapped === undefined) return undefined
  return (log?.meals ?? []).reduce((sum, meal) => sum + drinksIn(meal, kind), tapped)
}

/** The newest tapped drink or meal with one of this kind; a tie goes to the tapped drink. */
export function latestDrink(log: Log, kind: Kind): LatestDrink | undefined {
  const drink = log.drinks?.find((drink) => drink.kind === kind)
  const meal = log.meals?.find((meal) => drinksIn(meal, kind) > 0)
  if (meal && (!drink || Date.parse(meal.eaten_at) > Date.parse(drink.had_at))) {
    return { type: 'meal', meal }
  }
  return drink && { type: 'drink', drink }
}

/** The meal with one such drink less. */
export function withoutDrink(meal: Meal, kind: Kind): Meal {
  // The database counts the foods with this name, in any case.
  const position = (foods: string[]) => foods.findIndex((food) => food.toLowerCase() === kind)
  const list = position(meal.unchecked_foods) >= 0 ? 'unchecked_foods' : 'foods'
  return {
    ...meal,
    [list]: meal[list].toSpliced(position(meal[list]), 1),
    // Otherwise recognition would bring it back.
    removed_items: meal.awaiting_recognition
      ? [...meal.removed_items, NAMES[kind]]
      : meal.removed_items,
  }
}

export function mealLines(meal: Meal): string[] {
  const { foods, ingredients } = accepted(meal)
  return [
    foods.join(', '),
    ingredients.join(', '),
    ...meal.unconfirmed_ingredients.map((ingredient) => `${ingredient} (unconfirmed)`),
    meal.portion ? `Portion: ${meal.portion}` : '',
    meal.awaiting_recognition ? 'Foods not recognised yet' : '',
    isUnchecked(meal) ? 'Not checked' : '',
  ].filter(Boolean)
}

export function entriesNewestFirst({
  day,
  drinks = [],
  gutChecks = [],
  checkIns = [],
  meals = [],
}: Log): Entry[] {
  const entries: Entry[] = [
    ...drinks.map((drink) => ({ id: drink.id, time: drink.had_at, lines: [NAMES[drink.kind]] })),
    ...gutChecks.map((check) => ({
      id: check.id,
      time: check.checked_at,
      lines: gutCheckLines(check),
    })),
    ...checkIns
      .filter((checkIn) => checkIn.day === day)
      .map((checkIn) => ({
        id: checkIn.week,
        time: checkIn.measured_at,
        lines: [checkInText(checkIn)],
      })),
    ...meals.map((meal) => ({
      id: meal.id,
      time: meal.eaten_at,
      lines: mealLines(meal),
      meal,
    })),
  ]
  return entries.sort((a, b) => Date.parse(b.time) - Date.parse(a.time))
}
