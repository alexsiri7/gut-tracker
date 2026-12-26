import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import type { Send } from './App'
import { localDay } from './days'
import { getList } from './getList'
import { gutCheckLines, type SavedGutCheck } from './GutCheck'
import { GpSuggestion } from './WeeklyCheckIn'
import { type CheckIn, checkInText, dayOfMarkedLoss, isDue } from './weeklyMeasures'

type Kind = 'coffee' | 'water'
type Drink = { id: string; kind: Kind; had_at: string }
/**
 * What was logged on one day, and the check-ins of every week, each kind newest first. A kind that
 * never loaded is undefined.
 */
type Log = { day: string; drinks?: Drink[]; gutChecks?: SavedGutCheck[]; checkIns?: CheckIn[] }

const NAMES: Record<Kind, string> = { coffee: 'Coffee', water: 'Water' }
const GLASS_LITRES = 0.25

/** savesAway changes when an entry was saved elsewhere while this was on the screen. */
export function Today({ send, savesAway }: { send: Send; savesAway: number }) {
  const [log, setLog] = useState<Log>()
  const [failed, setFailed] = useState({ drinks: false, any: false })
  const [changing, setChanging] = useState(false)
  const [unconfirmed, setUnconfirmed] = useState(false)
  const latestLoad = useRef(0)

  const load = useCallback(async () => {
    const thisLoad = ++latestLoad.current
    const day = localDay(new Date())
    const [drinks, gutChecks, checkIns] = await Promise.all([
      getList<Drink>(send, `/api/drinks?day=${day}`),
      getList<SavedGutCheck>(send, `/api/gut-checks?day=${day}`),
      getList<CheckIn>(send, '/api/weekly-measures'),
    ])
    if (thisLoad !== latestLoad.current) return
    setFailed({ drinks: !drinks, any: !drinks || !gutChecks || !checkIns })
    setLog((shown) => {
      const kept = shown?.day === day ? shown : undefined
      return {
        day,
        drinks: drinks ?? kept?.drinks,
        gutChecks: gutChecks ?? kept?.gutChecks,
        checkIns: checkIns ?? kept?.checkIns,
      }
    })
  }, [send])

  useEffect(() => {
    function loadIfVisible() {
      if (document.visibilityState === 'visible') void load()
    }
    void load()
    document.addEventListener('visibilitychange', loadIfVisible)
    return () => document.removeEventListener('visibilitychange', loadIfVisible)
  }, [load, savesAway])

  async function change(path: string, init: RequestInit) {
    setChanging(true)
    setUnconfirmed(false)
    const response = await send(path, init)
    await load()
    setUnconfirmed(!response?.ok)
    setChanging(false)
  }

  function add(kind: Kind) {
    const now = new Date()
    void change('/api/drinks', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        kind,
        had_at: now.toISOString(),
        utc_offset_minutes: -now.getTimezoneOffset(),
      }),
    })
  }

  function undo(kind: Kind) {
    // Left open past midnight, the screen still shows drinks of a day that is over.
    if (log?.day !== localDay(new Date())) return void load()
    const newest = log.drinks?.find((drink) => drink.kind === kind)
    if (newest) void change(`/api/drinks/${newest.id}`, { method: 'DELETE' })
  }

  const count = (kind: Kind) => log?.drinks?.filter((drink) => drink.kind === kind).length
  const coffees = count('coffee')
  const glasses = count('water')
  // After a failed load the log may lack the last change, so undo could remove the wrong drink.
  const disabled = !log?.drinks || failed.drinks || changing
  const entries = log && newestFirst(log)
  const checkInDue = log?.checkIns && isDue(log.checkIns, log.day)

  return (
    <>
      <h1>Today</h1>
      <div className="counters">
        <section className="counter">
          <h2>Coffee</h2>
          <output aria-label="Coffees">{coffees}</output>
          <button type="button" className="add" disabled={disabled} onClick={() => add('coffee')}>
            Add coffee
          </button>
          <button type="button" disabled={disabled} onClick={() => undo('coffee')}>
            Undo coffee
          </button>
        </section>
        <section className="counter">
          <h2>Water</h2>
          <output aria-label="Water">
            {glasses !== undefined && `${glasses * GLASS_LITRES} L`}
          </output>
          <button type="button" className="add" disabled={disabled} onClick={() => add('water')}>
            Add water
          </button>
          <button type="button" disabled={disabled} onClick={() => undo('water')}>
            Undo water
          </button>
        </section>
      </div>
      <div className="links">
        <Link className="button" to="/gut-check">
          Gut check
        </Link>
        <Link className={checkInDue ? 'button due' : 'button'} to="/weekly-check-in">
          {checkInDue ? 'Weekly check-in due' : 'Weekly check-in'}
        </Link>
      </div>
      {log?.checkIns && dayOfMarkedLoss(log.checkIns) === log.day && <GpSuggestion />}
      {unconfirmed && (
        <p role="alert">The server did not confirm that. Check the log, then try again.</p>
      )}
      {failed.any && (
        <>
          <p>Not all of today's log could be loaded.</p>
          <button type="button" onClick={load}>
            Try again
          </button>
        </>
      )}
      {entries?.length === 0 && !failed.any && <p>Nothing logged yet.</p>}
      {entries?.map(({ id, time, lines }) => (
        <article key={id} className="entry">
          <div>
            {lines.map((line) => (
              <div key={line}>{line}</div>
            ))}
          </div>
          <time dateTime={time}>
            {new Date(time).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
          </time>
        </article>
      ))}
    </>
  )
}

function newestFirst({ day, drinks = [], gutChecks = [], checkIns = [] }: Log) {
  return [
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
  ].sort((a, b) => Date.parse(b.time) - Date.parse(a.time))
}
