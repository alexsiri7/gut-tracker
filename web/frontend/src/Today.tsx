import { type ChangeEvent, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import type { Send } from './App'
import { clockText, dayText, localDay, stampOf } from './days'
import { jsonRequest } from './jsonRequest'
import { MealPhoto } from './Meal'
import { accepted, isUnchecked, mealRequest, type SavedElsewhere } from './mealModel'
import { Sleep } from './Sleep'
import {
  countOf,
  entriesNewestFirst,
  type Kind,
  latestDrink,
  withoutDrink,
} from './todayLog'
import { useTodayLog } from './useTodayLog'
import { GpSuggestion } from './WeeklyCheckIn'
import { dayOfMarkedLoss, isDue } from './weeklyMeasures'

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
  const { log, failed, load } = useTodayLog(send, savesAway)
  const [changing, setChanging] = useState(false)
  const [unconfirmed, setUnconfirmed] = useState(false)

  async function change(path: string, init: RequestInit) {
    setChanging(true)
    setUnconfirmed(false)
    const response = await send(path, init)
    await load()
    setUnconfirmed(!response?.ok)
    setChanging(false)
  }

  function add(kind: Kind) {
    const { at: had_at, utc_offset_minutes } = stampOf()
    void change('/api/drinks', jsonRequest('POST', { kind, had_at, utc_offset_minutes }))
  }

  function undo(kind: Kind) {
    // Left open past midnight, the screen still shows drinks of a day that is over.
    if (log?.day !== localDay(new Date())) return void load()
    const latest = latestDrink(log, kind)
    if (!latest) return
    if (latest.type === 'meal') void change(...mealRequest(withoutDrink(latest.meal, kind)))
    else void change(`/api/drinks/${latest.drink.id}`, { method: 'DELETE' })
  }

  const coffees = countOf(log, 'coffee')
  const glasses = countOf(log, 'water')
  const disabled = !log?.drinks || failed.drinks || changing
  // After a failed load the log may lack the last change, so undo could remove the wrong drink.
  const undoDisabled = disabled || !log?.meals || failed.meals
  const entries = log && entriesNewestFirst(log)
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
      <p>
        Meal photos go to an outside AI service that recognises the food, unless you turn this off.{' '}
        <Link to="/settings">Photo recognition settings</Link>
      </p>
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
