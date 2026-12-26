import { useId, useState } from 'react'
import { Link, Route, Routes } from 'react-router'
import type { Send } from './App'
import { type OnSaveEndedAway, useSave } from './useSave'

const SYMPTOMS = ['pain', 'bloating', 'urgency'] as const
const RATINGS = [0, 1, 2, 3] as const
const STOOL_TYPES = [1, 2, 3, 4, 5, 6, 7] as const
type Symptom = (typeof SYMPTOMS)[number]
type Rating = (typeof RATINGS)[number]
type StoolType = (typeof STOOL_TYPES)[number]
/** null is a symptom that was not rated, or no bowel movement. */
type Answers = Record<Symptom, Rating | null> & { stool_type: StoolType | null }
export type SavedGutCheck = Answers & { id: string; checked_at: string }

const UNANSWERED: Answers = { pain: null, bloating: null, urgency: null, stool_type: null }
const SEVERITIES: Record<Rating, string> = { 0: 'None', 1: 'Mild', 2: 'Moderate', 3: 'Severe' }
const STOOL_DESCRIPTIONS: Record<StoolType, string> = {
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

function capitalised(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1)
}

/** The gut check and its page on GPs, which share this state so that a visit keeps the answers. */
export function GutCheck(props: { send: Send; onSaveEndedAway: OnSaveEndedAway }) {
  const [answers, setAnswers] = useState(UNANSWERED)
  const { save, saving, unconfirmed } = useSave(props.onSaveEndedAway)

  async function post() {
    const now = new Date()
    const response = await props.send('/api/gut-checks', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        ...answers,
        checked_at: now.toISOString(),
        utc_offset_minutes: -now.getTimezoneOffset(),
      }),
    })
    return response?.ok ?? false
  }

  async function saveAnswers() {
    // Otherwise a return from the page on GPs would offer the saved answers to save again.
    if (await save(post)) setAnswers(UNANSWERED)
  }

  const form = (
    <>
      <h1>Gut check</h1>
      <p>This is a record of how you feel, not a diagnosis.</p>
      <Link className="button" to="/gut-check/when-to-see-a-gp">
        When to see a GP
      </Link>
      <fieldset disabled={saving}>
        {SYMPTOMS.map((symptom) => (
          <Choices
            key={symptom}
            title={capitalised(symptom)}
            layout="ratings"
            options={RATINGS.map((rating) => ({
              value: rating,
              label: `${rating} ${SEVERITIES[rating]}`,
            }))}
            picked={answers[symptom]}
            onPick={(rating) => setAnswers({ ...answers, [symptom]: rating })}
          />
        ))}
        <p>Symptoms you leave blank are saved as not rated.</p>
        <Choices
          title="Bowel movement"
          layout="types"
          options={[
            { value: null, label: 'No bowel movement' },
            ...STOOL_TYPES.map((type) => ({
              value: type,
              label: `Type ${type}: ${STOOL_DESCRIPTIONS[type]}`,
            })),
          ]}
          picked={answers.stool_type}
          onPick={(stool_type) => setAnswers({ ...answers, stool_type })}
        />
      </fieldset>
      {unconfirmed && (
        <p role="alert">
          The server did not confirm that. Check the log on Today before you save again.
        </p>
      )}
      <button
        type="button"
        className="save"
        disabled={saving || Object.values(answers).every((answer) => answer === null)}
        onClick={saveAnswers}
      >
        Save
      </button>
    </>
  )

  return (
    <Routes>
      <Route path="when-to-see-a-gp" element={<WhenToSeeAGp />} />
      <Route path="*" element={form} />
    </Routes>
  )
}

function Choices<Value extends number | null>(props: {
  title: string
  layout: 'ratings' | 'types'
  options: { value: Value; label: string }[]
  picked: Value | null
  onPick: (value: Value) => void
}) {
  const id = useId()
  return (
    <section>
      <h2 id={id}>{props.title}</h2>
      <div role="radiogroup" aria-labelledby={id} className={props.layout}>
        {props.options.map(({ value, label }) => (
          <label key={label}>
            <input
              type="radio"
              name={id}
              checked={props.picked === value}
              onChange={() => props.onPick(value)}
            />
            {label}
          </label>
        ))}
      </div>
    </section>
  )
}

// Signs and advice follow the NHS pages on IBS, bleeding from the bottom and bowel cancer.
function WhenToSeeAGp() {
  return (
    <>
      <h1>When to see a GP</h1>
      <p>
        gut-tracker only keeps a record. It cannot diagnose anything or tell you that a symptom is
        harmless.
      </p>
      <h2>Contact a GP, rather than keep tracking, if you have:</h2>
      <ul>
        <li>blood in your stool, or bleeding from your bottom</li>
        <li>weight loss you cannot explain</li>
        <li>
          a lasting change in your bowel habit, such as looser, thinner or more frequent stools for
          3 weeks or more
        </li>
        <li>a lump or swelling in your tummy</li>
        <li>pain or bloating that is severe or does not go away</li>
        <li>unusual tiredness, breathlessness or paler skin than usual</li>
      </ul>
      <h2>Ask for an urgent GP appointment or call NHS 111 if:</h2>
      <ul>
        <li>your stools are black or dark red</li>
        <li>you have bloody diarrhoea</li>
        <li>you have lost a lot of weight and cannot explain it</li>
        <li>you have a hard lump or swelling in your tummy</li>
        <li>
          you are breathless or notice your heartbeat, and your skin is paler than usual
        </li>
      </ul>
      <h2>Call 999 or go to A&amp;E if:</h2>
      <ul>
        <li>you are bleeding from your bottom and it does not stop</li>
        <li>there is a lot of blood, or there are large blood clots</li>
      </ul>
      <p>If you are worried about a symptom that is not listed, contact a GP too.</p>
      <Link className="button" to="/gut-check" onClick={() => window.scrollTo(0, 0)}>
        Back to gut check
      </Link>
    </>
  )
}
