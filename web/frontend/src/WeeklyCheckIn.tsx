import { type FormEvent, useCallback, useEffect, useRef, useState } from 'react'
import type { Send } from './App'
import { dayText, localDay } from './days'
import { getList } from './getList'
import { Trend } from './Trend'
import { type OnSaveEndedAway, useSave } from './useSave'
import {
  capitalised,
  type CheckIn,
  checkInThisWeek,
  dayOfMarkedLoss,
  lastValue,
  type Measure,
  MEASURES,
  trend,
} from './weeklyMeasures'

type Props = { send: Send; onSaveEndedAway: OnSaveEndedAway }

export function WeeklyCheckIn({ send, onSaveEndedAway }: Props) {
  const [loaded, setLoaded] = useState<{ day: string; checkIns: CheckIn[] }>()
  const [loadFailed, setLoadFailed] = useState(false)
  const dayLoaded = useRef<string>(undefined)

  const load = useCallback(async () => {
    const day = localDay(new Date())
    dayLoaded.current = day
    setLoadFailed(false)
    const checkIns = await getList<CheckIn>(send, '/api/weekly-measures')
    if (dayLoaded.current !== day) return
    setLoaded(checkIns && { day, checkIns })
    setLoadFailed(!checkIns)
  }, [send])

  useEffect(() => {
    // Reopened on another day, the form must start from that day's week. Within a day it keeps
    // what the user typed.
    function startAgainOnAnotherDay() {
      if (document.visibilityState !== 'visible') return
      if (dayLoaded.current === localDay(new Date())) return
      setLoaded(undefined)
      void load()
    }
    void load()
    document.addEventListener('visibilitychange', startAgainOnAnotherDay)
    return () => document.removeEventListener('visibilitychange', startAgainOnAnotherDay)
  }, [load])

  return (
    <>
      <h1>Weekly check-in</h1>
      {loadFailed && (
        <>
          <p>Your earlier check-ins could not be loaded.</p>
          <button type="button" onClick={load}>
            Try again
          </button>
        </>
      )}
      {loaded && (
        <CheckInForm
          key={loaded.day}
          send={send}
          onSaveEndedAway={onSaveEndedAway}
          checkIns={loaded.checkIns}
        />
      )}
    </>
  )
}

/** Shown when dayOfMarkedLoss finds one. */
export function GpSuggestion() {
  return (
    <p className="notice">
      Your weight is 5 percent or more below a weight you recorded in the last six months. If you
      did not mean to lose weight, contact a GP.
    </p>
  )
}

function CheckInForm({ send, onSaveEndedAway, checkIns }: Props & { checkIns: CheckIn[] }) {
  const thisWeek = checkInThisWeek(checkIns, localDay(new Date()))
  // A measure skipped this week stays blank: its last value is not this week's.
  const startingValue = (measure: Measure) =>
    String((thisWeek ? thisWeek[measure] : lastValue(checkIns, measure)) ?? '')
  const [weight, setWeight] = useState(() => startingValue('weight_kg'))
  const [waist, setWaist] = useState(() => startingValue('waist_cm'))
  const { save, saving, unconfirmed } = useSave(onSaveEndedAway)

  async function put() {
    const now = new Date()
    const response = await send('/api/weekly-measures', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        weight_kg: weight === '' ? null : Number(weight),
        waist_cm: waist === '' ? null : Number(waist),
        measured_at: now.toISOString(),
        utc_offset_minutes: -now.getTimezoneOffset(),
      }),
    })
    return response?.ok ?? false
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    void save(put)
  }

  return (
    <form onSubmit={submit}>
      {dayOfMarkedLoss(checkIns) && <GpSuggestion />}
      {thisWeek && (
        <p>
          You checked in this week, on {dayText(thisWeek.day, { weekday: 'long' })}. Saving replaces
          that check-in.
        </p>
      )}
      <fieldset disabled={saving}>
        <p>A blank field is skipped.</p>
        <MeasureField measure="weight_kg" value={weight} onChange={setWeight} checkIns={checkIns} />
        <MeasureField measure="waist_cm" value={waist} onChange={setWaist} checkIns={checkIns} />
      </fieldset>
      {unconfirmed && <p role="alert">The server did not confirm that. Try again.</p>}
      <button className="save" disabled={saving || (weight === '' && waist === '')}>
        Save
      </button>
    </form>
  )
}

function MeasureField(props: {
  measure: Measure
  /** Blank when skipped. */
  value: string
  onChange: (value: string) => void
  checkIns: CheckIn[]
}) {
  const { measure, value, onChange, checkIns } = props
  const { name, unit, min, max, step } = MEASURES[measure]
  const input = useRef<HTMLInputElement>(null)
  const last = lastValue(checkIns, measure)
  const values = trend(checkIns, measure)

  function change(by: number) {
    if (value === '') return onChange(String(last ?? ''))
    const changed = Math.round((Number(value) + by) * 10) / 10
    onChange(String(Math.min(max, Math.max(min, changed))))
  }

  function skip() {
    // Text that is not a number already has the value '', so React would leave it standing.
    if (input.current) input.current.value = ''
    onChange('')
  }

  return (
    <section className="measure">
      <label htmlFor={measure}>
        {capitalised(name)} ({unit})
      </label>
      <div className="stepper">
        <button
          type="button"
          aria-label={`Lower ${name}`}
          disabled={value === '' && last === undefined}
          onClick={() => change(-step)}
        >
          −
        </button>
        <input
          ref={input}
          id={measure}
          type="number"
          inputMode="decimal"
          step="0.1"
          min={min}
          max={max}
          value={value}
          onChange={(event) => onChange(event.target.value)}
        />
        <button
          type="button"
          aria-label={`Raise ${name}`}
          disabled={value === '' && last === undefined}
          onClick={() => change(step)}
        >
          +
        </button>
        <button type="button" aria-label={`Skip ${name}`} onClick={skip}>
          Skip
        </button>
      </div>
      {values.length > 0 && <Trend name={capitalised(name)} unit={unit} values={values} />}
    </section>
  )
}
