import { capitalised } from './weeklyMeasures'

export const SYMPTOMS = ['pain', 'bloating', 'urgency'] as const
export const RATINGS = [0, 1, 2, 3] as const
export const STOOL_TYPES = [1, 2, 3, 4, 5, 6, 7] as const

export type Symptom = (typeof SYMPTOMS)[number]
export type Rating = (typeof RATINGS)[number]
export type StoolType = (typeof STOOL_TYPES)[number]
/** null is a symptom that was not rated, or no bowel movement. */
export type Answers = Record<Symptom, Rating | null> & { stool_type: StoolType | null }
export type SavedGutCheck = Answers & { id: string; checked_at: string }

export const UNANSWERED: Answers = { pain: null, bloating: null, urgency: null, stool_type: null }
export const SEVERITIES: Record<Rating, string> = { 0: 'None', 1: 'Mild', 2: 'Moderate', 3: 'Severe' }
export const STOOL_DESCRIPTIONS: Record<StoolType, string> = {
  1: 'Separate hard lumps, like nuts',
  2: 'Sausage-shaped but lumpy',
  3: 'Sausage-shaped with cracks on the surface',
  4: 'Smooth and soft, like a sausage or snake',
  5: 'Soft blobs with clear-cut edges',
  6: 'Mushy pieces with ragged edges',
  7: 'Entirely liquid, no solid pieces',
}

/** The lines the log shows for a saved gut check. They name only what was recorded. */
export function gutCheckLines(check: SavedGutCheck): string[] {
  const ratings = SYMPTOMS.flatMap((symptom) => {
    const rating = check[symptom]
    if (rating === null) return []
    return `${rating === 0 ? 'no' : SEVERITIES[rating].toLowerCase()} ${symptom}`
  }).join(', ')
  const lines = ratings ? [capitalised(ratings)] : []
  if (check.stool_type !== null) {
    const description = STOOL_DESCRIPTIONS[check.stool_type].toLowerCase()
    lines.push(`Type ${check.stool_type} bowel movement: ${description}`)
  }
  return lines
}
