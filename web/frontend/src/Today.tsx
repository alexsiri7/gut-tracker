import { type ChangeEvent, useCallback, useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import type { Send } from './App'
import { dayText, localDay } from './days'
import { getList } from './getList'
import { type Meal, MealPhoto, type SavedElsewhere } from './Meal'

type Kind = 'coffee' | 'water'
type Drink = { id: string; kind: Kind; had_at: string }
/** The drinks and meals of one day, both newest first. */
type Log = { day: string; drinks: Drink[]; meals: Meal[] }

const NAMES: Record<Kind, string> = { coffee: 'Coffee', water: 'Water' }
const GLASS_LITRES = 0.25

export function Today({ send, onPhoto }: { send: Send; onPhoto: (photo: File) => void }) {
  const navigate = useNavigate()
  const location = useLocation()
  const savedElsewhere: SavedElsewhere | null = location.state
  const [log, setLog] = useState<Log>()
  const [loadFailed, setLoadFailed] = useState(false)
  const [changing, setChanging] = useState(false)
  const [unconfirmed, setUnconfirmed] = useState(false)
  const latestLoad = useRef(0)

  const load = useCallback(async () => {
    const thisLoad = ++latestLoad.current
    const day = localDay(new Date())
    const [drinks, meals] = await Promise.all([
      getList<Drink>(send, `/api/drinks?day=${day}`),
      getList<Meal>(send, `/api/meals?day=${day}`),
    ])
    if (thisLoad !== latestLoad.current) return
    const loaded = drinks && meals && { day, drinks, meals }
    setLoadFailed(!loaded)
    if (loaded) setLog(loaded)
    else setLog((shown) => (shown?.day === day ? shown : undefined))
  }, [send])

  useEffect(() => {
    function loadIfVisible() {
      if (document.visibilityState === 'visible') void load()
    }
    void load()
    document.addEventListener('visibilitychange', loadIfVisible)
    return () => document.removeEventListener('visibilitychange', loadIfVisible)
    // A meal whose save ends after the user came back here arrives with a new location.
  }, [load, location.key])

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

  const entries = log && newestFirst(log)

  function pick(event: ChangeEvent<HTMLInputElement>) {
    const photo = event.target.files?.[0]
    if (!photo) return
    onPhoto(photo)
    void navigate('/meals/new')
  }

  return (
    <>
      <h1>Today</h1>
      <div className="pickers">
        <label className="button">
          Take photo
          <input type="file" accept="image/*" capture="environment" onChange={pick} />
        </label>
        <label className="button">
          Choose photo
          <input type="file" accept="image/*" onChange={pick} />
        </label>
      </div>
      {savedElsewhere && (
        <p role="status">
          Saved in the log of {dayText(savedElsewhere.day, { dateStyle: 'full' })}.{' '}
          <Link to={`/meals/${savedElsewhere.id}`}>Edit</Link>
        </p>
      )}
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
      {entries?.length === 0 && <p>Nothing logged yet.</p>}
      {entries?.map((entry) => (
        <article key={entry.id} className="entry">
          {'kind' in entry ? (
            <span className="what">{NAMES[entry.kind]}</span>
          ) : (
            <MealSummary send={send} meal={entry} />
          )}
          <time dateTime={timeOf(entry)}>
            {new Date(timeOf(entry)).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
          </time>
          {'eaten_at' in entry && (
            <button
              type="button"
              aria-label={`Edit ${entry.name ?? 'Meal'}`}
              onClick={() => navigate(`/meals/${entry.id}`)}
            >
              Edit
            </button>
          )}
        </article>
      ))}
    </>
  )
}

function MealSummary({ send, meal }: { send: Send; meal: Meal }) {
  return (
    <>
      <MealPhoto send={send} meal={meal} />
      <div className="what">
        <strong>{meal.name ?? 'Meal'}</strong>
        {meal.foods.length > 0 && <div>{meal.foods.join(', ')}</div>}
        {meal.ingredients.length > 0 && (
          <div className="ingredients">{meal.ingredients.join(', ')}</div>
        )}
      </div>
    </>
  )
}

const timeOf = (entry: Drink | Meal) => ('kind' in entry ? entry.had_at : entry.eaten_at)

function newestFirst({ drinks, meals }: Log): (Drink | Meal)[] {
  return [...drinks, ...meals].sort((a, b) => Date.parse(timeOf(b)) - Date.parse(timeOf(a)))
}
