import { useCallback, useRef, useState } from 'react'
import type { Send } from './App'
import { getList } from './getList'
import { useLoadWhenShown } from './useLoadWhenShown'

type Suspect = {
  name: string
  bad_days_with: number
  days_with: number
  bad_days_without: number
  days_without: number
  too_few_days: boolean
}

/** savesAway changes when an entry was saved elsewhere while this was on the screen. */
export function Suspects({ send, savesAway }: { send: Send; savesAway: number }) {
  const [suspects, setSuspects] = useState<Suspect[] | 'failed'>()
  const latestLoad = useRef(0)

  const load = useCallback(async () => {
    const thisLoad = ++latestLoad.current
    const loaded = await getList<Suspect>(send, '/api/suspects')
    if (thisLoad === latestLoad.current) setSuspects(loaded ?? 'failed')
  }, [send])
  useLoadWhenShown(load, savesAway)

  return (
    <>
      <h1>Suspects</h1>
      <p>
        How many days were bad, or had a bad day after them, with and without each food, drink or
        short night. A day is bad when you rate a symptom 2 or higher. Days without a rating are left
        out. Short sleep is under 6 hours.
      </p>
      <p>These counts show what tends to come before bad days, not what causes them.</p>
      {suspects === 'failed' && (
        <>
          <p>Your suspects could not be loaded.</p>
          <button type="button" onClick={load}>
            Try again
          </button>
        </>
      )}
      {suspects?.length === 0 && (
        <p>No suspects yet. Log what you eat and drink, and rate your symptoms on the same days.</p>
      )}
      {suspects !== 'failed' &&
        suspects?.map((suspect) => (
          <article key={suspect.name} className="suspect" aria-label={suspect.name}>
            <h2>{suspect.name}</h2>
            <p>
              Bad: {suspect.bad_days_with} of {suspect.days_with} days with
            </p>
            <p>
              Bad: {suspect.bad_days_without} of {suspect.days_without} days without
            </p>
            {suspect.too_few_days && <p>Too few days to compare</p>}
          </article>
        ))}
    </>
  )
}
