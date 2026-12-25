import { useCallback, useEffect, useRef, useState } from 'react'
import type { Send } from './App'

type Kind = 'coffee' | 'water'
type Drink = { id: string; kind: Kind; had_at: string }
/** The drinks of one day, newest first. */
type Log = { day: string; drinks: Drink[] }

const NAMES: Record<Kind, string> = { coffee: 'Coffee', water: 'Water' }
const GLASS_LITRES = 0.25

export function Today({ send }: { send: Send }) {
  const [log, setLog] = useState<Log>()
  const [loadFailed, setLoadFailed] = useState(false)
  const [changing, setChanging] = useState(false)
  const [unconfirmed, setUnconfirmed] = useState(false)
  const latestLoad = useRef(0)

  const load = useCallback(async () => {
    const thisLoad = ++latestLoad.current
    const day = localDay(new Date())
    const response = await send(`/api/drinks?day=${day}`)
    const drinks: Drink[] | undefined = response?.ok
      ? await response.json().catch(() => undefined)
      : undefined
    if (thisLoad !== latestLoad.current) return
    setLoadFailed(!drinks)
    if (drinks) setLog({ day, drinks })
    else setLog((shown) => (shown?.day === day ? shown : undefined))
  }, [send])

  useEffect(() => {
    function loadIfVisible() {
      if (document.visibilityState === 'visible') void load()
    }
    void load()
    document.addEventListener('visibilitychange', loadIfVisible)
    return () => document.removeEventListener('visibilitychange', loadIfVisible)
  }, [load])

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
    const newest = log.drinks.find((drink) => drink.kind === kind)
    if (newest) void change(`/api/drinks/${newest.id}`, { method: 'DELETE' })
  }

  const count = (kind: Kind) => log?.drinks.filter((drink) => drink.kind === kind).length
  const coffees = count('coffee')
  const glasses = count('water')
  // After a failed load the log may lack the last change, so undo could remove the wrong drink.
  const disabled = !log || loadFailed || changing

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
      {unconfirmed && (
        <p role="alert">The server did not confirm that. Check the log, then try again.</p>
      )}
      {loadFailed && (
        <>
          <p>Today's log could not be loaded.</p>
          <button type="button" onClick={load}>
            Try again
          </button>
        </>
      )}
      {log?.drinks.length === 0 && <p>Nothing logged yet.</p>}
      {log?.drinks.map((drink) => (
        <article key={drink.id} className="entry">
          <span>{NAMES[drink.kind]}</span>
          <time dateTime={drink.had_at}>
            {new Date(drink.had_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
          </time>
        </article>
      ))}
    </>
  )
}

/** The phone's calendar date, as YYYY-MM-DD. */
function localDay(time: Date): string {
  const month = String(time.getMonth() + 1).padStart(2, '0')
  const date = String(time.getDate()).padStart(2, '0')
  return `${time.getFullYear()}-${month}-${date}`
}
