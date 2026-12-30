import { useState } from 'react'
import { Link, Route, Routes } from 'react-router'
import type { Send } from './App'
import { Choices } from './Choices'
import {
  RATINGS,
  SEVERITIES,
  STOOL_DESCRIPTIONS,
  STOOL_TYPES,
  SYMPTOMS,
  UNANSWERED,
} from './gutCheckModel'
import { type OnSaveEndedAway, useSave } from './useSave'
import { capitalised } from './weeklyMeasures'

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
