import { type ChangeEvent, useCallback, useRef, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import type { Send } from './App'
import { clockText, dayText, localDay } from './days'
import { getList } from './getList'
import { gutCheckLines, type SavedGutCheck } from './GutCheck'
import { MealPhoto } from './Meal'
import {
  accepted,
  isUnchecked,
  type Meal,
  mealRequest,
  RECOGNITION_TIMEOUT,
  type SavedElsewhere,
} from './mealModel'
import { Sleep } from './Sleep'
import { useLoadWhenShown } from './useLoadWhenShown'
import { GpSuggestion } from './WeeklyCheckIn'
import { type CheckIn, checkInText, dayOfMarkedLoss, isDue } from './weeklyMeasures'

type Kind = 'coffee' | 'water'
type Drink = { id: string; kind: Kind; had_at: string }
/**
 * What was logged on one day, and the check-ins of every week, each kind newest first. A kind that
 * never loaded is undefined.
 */
type Log = {
  day: string
  drinks?: Drink[]
  gutChecks?: SavedGutCheck[]
  checkIns?: CheckIn[]
  meals?: Meal[]
}

const NAMES: Record<Kind, string> = { coffee: 'Coffee', water: 'Water' }
const GLASS_LITRES = 0.25

/** savesAway changes when an entry was saved elsewhere while this was on the screen. */
export function Today(props: {
  send: Send
  savesAway: number
  onPhoto: (photo: File) => void
}) {
  const { send, savesAway, onPhoto } = props
  const navigate = useNavigate()
  const savedElsewhere: SavedElsewhere | null = useLocation().state
  const [log, setLog] = useState<Log>()
  const [failed, setFailed] = useState({ drinks: false, meals: false, any: false })
  const [changing, setChanging] = useState(false)
  const [unconfirmed, setUnconfirmed] = useState(false)
  const latestLoad = useRef(0)
  const newestLoad = useRef<Promise<void>>(undefined)

  const loadOnce = useCallback(async () => {
    const thisLoad = ++latestLoad.current
    const day = localDay(new Date())
    const [drinks, gutChecks, checkIns, meals] = await Promise.all([
      getList<Drink>(send, `/api/drinks?day=${day}`),
      getList<SavedGutCheck>(send, `/api/gut-checks?day=${day}`),
      getList<CheckIn>(send, '/api/weekly-measures'),
      getList<Meal>(send, `/api/meals?day=${day}`),
    ])
    if (thisLoad !== latestLoad.current) return newestLoad.current
    setFailed({
      drinks: !drinks,
      meals: !meals,
      any: !drinks || !gutChecks || !checkIns || !meals,
    })
    setLog((shown) => {
      const kept = shown?.day === day ? shown : undefined
      return {
        day,
        drinks: drinks ?? kept?.drinks,
        gutChecks: gutChecks ?? kept?.gutChecks,
        checkIns: checkIns ?? kept?.checkIns,
        meals: meals ?? kept?.meals,
      }
    })
  }, [send])

  /** Ends when the newest load does, so that what is shown then includes what this one was for. */
  const load = useCallback(() => (newestLoad.current = loadOnce()), [loadOnce])
  useLoadWhenShown(load, savesAway)

  /** Has the server fill in the meals that still await recognition, and shows the result. */
  const finishRecognition = useCallback(async () => {
    const response = await send('/api/meals/recognition', {
      method: 'POST',
      signal: AbortSignal.timeout(RECOGNITION_TIMEOUT),
    })
    const filledIn: string[] = response?.ok ? await response.json().catch(() => []) : []
    if (filledIn.length > 0) await load()
  }, [send, load])
  useLoadWhenShown(finishRecognition, savesAway)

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
    const drink = log.drinks?.find((drink) => drink.kind === kind)
    const meal = log.meals?.find((meal) => drinksIn(meal, kind) > 0)
    if (meal && (!drink || Date.parse(meal.eaten_at) > Date.parse(drink.had_at))) {
      void change(...mealRequest(withoutDrink(meal, kind)))
    } else if (drink) void change(`/api/drinks/${drink.id}`, { method: 'DELETE' })
  }

  function count(kind: Kind) {
    const tapped = log?.drinks?.filter((drink) => drink.kind === kind).length
    if (tapped === undefined) return undefined
    return (log?.meals ?? []).reduce((sum, meal) => sum + drinksIn(meal, kind), tapped)
  }
  const coffees = count('coffee')
  const glasses = count('water')
  const disabled = !log?.drinks || failed.drinks || changing
  // After a failed load the log may lack the last change, so undo could remove the wrong drink.
  const undoDisabled = disabled || !log?.meals || failed.meals
  const entries = log && newestFirst(log)
  const checkInDue = log?.checkIns && isDue(log.checkIns, log.day)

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
          <button type="button" disabled={undoDisabled} onClick={() => undo('coffee')}>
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
          <button type="button" disabled={undoDisabled} onClick={() => undo('water')}>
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
      <Sleep send={send} />
      {entries?.length === 0 && !failed.any && <p>Nothing logged yet.</p>}
      {entries?.map(({ id, time, lines, meal }) => (
        <article key={id} className="entry">
          {meal && <MealPhoto send={send} meal={meal} />}
          <div className="what">
            {meal && <strong>{meal.name ?? 'Meal'}</strong>}
            {lines.map((line, position) => (
              <div key={position}>{line}</div>
            ))}
            {meal && isUnchecked(meal) && (
              <button
                type="button"
                aria-label={`Looks right: ${meal.name ?? 'Meal'}`}
                disabled={changing || failed.meals}
                onClick={() => change(...mealRequest(accepted(meal)))}
              >
                Looks right
              </button>
            )}
          </div>
          <time dateTime={time}>{clockText(time)}</time>
          {meal && (
            <button
              type="button"
              aria-label={`Edit ${meal.name ?? 'Meal'}`}
              onClick={() => navigate(`/meals/${meal.id}`)}
            >
              Edit
            </button>
          )}
        </article>
      ))}
    </>
  )
}

function mealLines(meal: Meal): string[] {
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

function drinksIn(meal: Meal, kind: Kind): number {
  return kind === 'coffee' ? meal.coffees : meal.glasses_of_water
}

/** The meal with one such drink less. */
function withoutDrink(meal: Meal, kind: Kind): Meal {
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

type Entry = { id: string; time: string; lines: string[]; meal?: Meal }

function newestFirst({ day, drinks = [], gutChecks = [], checkIns = [], meals = [] }: Log) {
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
