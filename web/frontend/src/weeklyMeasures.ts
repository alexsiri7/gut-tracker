import { daysBetween } from './days'

export type Measure = 'weight_kg' | 'waist_cm'
/** The check-in of one week, which starts on a Monday. A null measure was skipped. */
export type CheckIn = Record<Measure, number | null> & {
  week: string
  day: string
  measured_at: string
}
export type Recorded = { day: string; value: number }

/** The limits are those of the weekly_measures table. */
export const MEASURES = {
  weight_kg: { name: 'weight', unit: 'kg', min: 20, max: 400, step: 0.1 },
  waist_cm: { name: 'waist', unit: 'cm', min: 30, max: 300, step: 0.5 },
} satisfies Record<Measure, object>

const DAYS_BETWEEN_CHECK_INS = 7
const VALUES_IN_TREND = 6
/** The longest that six months can be. */
const SIX_MONTHS_IN_DAYS = 184

// Every list of check-ins is newest first, as the server gives it.

export function isDue(checkIns: CheckIn[], today: string): boolean {
  const last = checkIns[0]
  return !last || daysBetween(last.day, today) >= DAYS_BETWEEN_CHECK_INS
}

export function checkInThisWeek(checkIns: CheckIn[], today: string): CheckIn | undefined {
  return checkIns.find(({ week }) => {
    const days = daysBetween(week, today)
    return days >= 0 && days < 7
  })
}

function recorded(checkIns: CheckIn[], measure: Measure): Recorded[] {
  return checkIns.flatMap((checkIn) => {
    const value = checkIn[measure]
    return value === null ? [] : [{ day: checkIn.day, value }]
  })
}

export function lastValue(checkIns: CheckIn[], measure: Measure): number | undefined {
  return recorded(checkIns, measure)[0]?.value
}

/** Oldest first. */
export function trend(checkIns: CheckIn[], measure: Measure): Recorded[] {
  return recorded(checkIns, measure).slice(0, VALUES_IN_TREND).reverse()
}

/** The day of the newest weight, if that is 5 percent or more below one of the six months before. */
export function dayOfMarkedLoss(checkIns: CheckIn[]): string | undefined {
  const [newest, ...earlier] = recorded(checkIns, 'weight_kg')
  if (!newest) return undefined
  // In tenths of a kilogram, so that exactly 5 percent counts.
  const tenths = (weight: number) => Math.round(weight * 10)
  const isMarked = earlier.some(
    ({ day, value }) =>
      daysBetween(day, newest.day) <= SIX_MONTHS_IN_DAYS &&
      tenths(newest.value) * 100 <= tenths(value) * 95,
  )
  return isMarked ? newest.day : undefined
}

/** Names only what was recorded, such as "Weight 83.7 kg, waist 94 cm". */
export function checkInText(checkIn: CheckIn): string {
  const text = (['weight_kg', 'waist_cm'] as const)
    .filter((measure) => checkIn[measure] !== null)
    .map((measure) => `${MEASURES[measure].name} ${checkIn[measure]} ${MEASURES[measure].unit}`)
    .join(', ')
  return capitalised(text)
}

export function capitalised(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1)
}
