import { type FormEvent, useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import type { Send } from './App'
import { localDay } from './days'
import { type OnSaveEndedAway, useSave } from './useSave'

export type Meal = {
  id: string
  /** null when the user has not named it. */
  name: string | null
  foods: string[]
  ingredients: string[]
  eaten_at: string
  utc_offset_minutes: number
}

/** A meal saved under another day than the phone's, which Today therefore does not list. */
export type SavedElsewhere = { id: string; day: string }

const LONGEST_EDGE = 1600
// The limits of the meals table.
const LONGEST_TEXT = 100
const MOST_ITEMS = 50

type Props = { send: Send; onSaveEndedAway: OnSaveEndedAway }

export function NewMeal({ photo, ...props }: Props & { photo: File }) {
  const [meal] = useState<Meal>(() => ({
    id: crypto.randomUUID(),
    name: null,
    foods: [],
    ingredients: [],
    ...eatenAt(new Date()),
  }))
  const [jpeg, setJpeg] = useState<Blob>()
  const [unreadable, setUnreadable] = useState(false)

  useEffect(() => {
    shrink(photo).then(setJpeg, () => setUnreadable(true))
  }, [photo])

  if (unreadable) {
    return (
      <>
        <h1>New meal</h1>
        <p role="alert">This photo cannot be read.</p>
        <Link to="/" replace>
          Pick another photo
        </Link>
      </>
    )
  }
  return <MealForm {...props} title="New meal" meal={meal} newPhoto={jpeg ?? 'preparing'} />
}

export function EditMeal(props: Props) {
  const { send } = props
  const { id } = useParams()
  const [meal, setMeal] = useState<Meal | 'missing' | 'failed'>()

  const load = useCallback(async () => {
    setMeal(undefined)
    const response = await send(`/api/meals/${id}`)
    if (response?.status === 404) return setMeal('missing')
    setMeal(response?.ok ? await response.json().catch(() => 'failed') : 'failed')
  }, [send, id])

  useEffect(() => void load(), [load])

  if (typeof meal === 'object') {
    return <MealForm {...props} title="Edit meal" meal={meal} />
  }
  return (
    <>
      <h1>Edit meal</h1>
      {meal === 'missing' && <p role="alert">This meal was not found.</p>}
      {meal === 'failed' && (
        <>
          <p role="alert">This meal could not be loaded.</p>
          <button type="button" onClick={load}>
            Try again
          </button>
        </>
      )}
    </>
  )
}

function MealForm(
  props: Props & {
    title: string
    meal: Meal
    /** Only for a meal that is not saved yet. */
    newPhoto?: Blob | 'preparing'
  },
) {
  const { send, meal, newPhoto } = props
  const [name, setName] = useState(meal.name ?? '')
  const [eaten, setEaten] = useState(() => localMinute(meal.eaten_at))
  const [foods, setFoods] = useState(meal.foods)
  const [ingredients, setIngredients] = useState(meal.ingredients)
  // Text typed in an "Add" field that is not in its list yet. Saving includes it.
  const [nextFood, setNextFood] = useState('')
  const [nextIngredient, setNextIngredient] = useState('')
  const { save, saving, unconfirmed } = useSave(props.onSaveEndedAway)

  async function put(path: string, type: string, body: BodyInit) {
    const response = await send(path, { method: 'PUT', headers: { 'Content-Type': type }, body })
    return response?.ok ?? false
  }

  function saveMeal() {
    // Unless the user changes it, the time keeps its offset, and so its day, in another time zone.
    const { eaten_at, utc_offset_minutes } =
      eaten === localMinute(meal.eaten_at) ? meal : eatenAt(new Date(eaten))
    const details: Omit<Meal, 'id'> = {
      name: name.trim() || null,
      foods: withItem(foods, nextFood),
      ingredients: withItem(ingredients, nextIngredient),
      eaten_at,
      utc_offset_minutes,
    }
    const address = `/api/meals/${meal.id}`
    const putAll = async () =>
      (!(newPhoto instanceof Blob) || (await put(`${address}/photo`, 'image/jpeg', newPhoto))) &&
      (await put(address, 'application/json', JSON.stringify(details)))
    const day = dayAt(eaten_at, utc_offset_minutes)
    const elsewhere: SavedElsewhere | null =
      day === localDay(new Date()) ? null : { id: meal.id, day }
    void save(putAll, { replace: true, state: elsewhere })
  }

  return (
    <>
      <h1>{props.title}</h1>
      <fieldset className="meal" disabled={saving}>
        {newPhoto ? (
          <Photo jpeg={newPhoto instanceof Blob ? newPhoto : undefined} alt="Photo of the meal" />
        ) : (
          <MealPhoto send={send} meal={meal} />
        )}
        <label>
          Name
          <input
            value={name}
            maxLength={LONGEST_TEXT}
            onChange={(event) => setName(event.target.value)}
          />
        </label>
        <label>
          Eaten at
          <input
            type="datetime-local"
            value={eaten}
            onChange={(event) => setEaten(event.target.value)}
          />
        </label>
        <Items
          label="Add food"
          items={foods}
          onItems={setFoods}
          next={nextFood}
          onNext={setNextFood}
        />
        <Items
          label="Add ingredient"
          items={ingredients}
          onItems={setIngredients}
          next={nextIngredient}
          onNext={setNextIngredient}
        />
        {unconfirmed && (
          <p role="alert">The server did not confirm that. Tap Save to try again.</p>
        )}
        <div className="actions">
          <Link className="button" to="/" replace>
            Cancel
          </Link>
          <button
            type="button"
            className="save"
            disabled={!eaten || newPhoto === 'preparing'}
            onClick={saveMeal}
          >
            Save
          </button>
        </div>
      </fieldset>
    </>
  )
}

function Items(props: {
  label: string
  items: string[]
  onItems: (items: string[]) => void
  next: string
  onNext: (text: string) => void
}) {
  const full = props.items.length >= MOST_ITEMS

  function add(event: FormEvent) {
    event.preventDefault()
    props.onItems(withItem(props.items, props.next))
    props.onNext('')
  }

  return (
    <>
      <form className="add-item" onSubmit={add}>
        <label>
          {props.label}
          <input
            value={props.next}
            maxLength={LONGEST_TEXT}
            disabled={full}
            onChange={(event) => props.onNext(event.target.value)}
          />
        </label>
        <button type="submit" disabled={full}>
          Add
        </button>
      </form>
      {full && <p>That is the most a meal can list.</p>}
      <ul className="items">
        {props.items.map((item) => (
          <li key={item}>
            {item}
            <button
              type="button"
              aria-label={`Remove ${item}`}
              onClick={() => props.onItems(props.items.filter((other) => other !== item))}
            >
              Remove
            </button>
          </li>
        ))}
      </ul>
    </>
  )
}

/** The photo of a saved meal. An <img> cannot send the session itself, so this fetches it. */
export function MealPhoto({ send, meal }: { send: Send; meal: Meal }) {
  const [jpeg, setJpeg] = useState<Blob | 'failed'>()

  useEffect(() => {
    async function load() {
      const response = await send(`/api/meals/${meal.id}/photo`)
      setJpeg(response?.ok ? await response.blob().catch(() => 'failed' as const) : 'failed')
    }
    void load()
  }, [send, meal.id])

  if (jpeg === 'failed') return <div className="photo">Photo not loaded</div>
  return <Photo jpeg={jpeg} alt={`Photo of ${meal.name ?? 'the meal'}`} />
}

/** Holds the photo's place until there is a photo. */
function Photo({ jpeg, alt }: { jpeg?: Blob; alt: string }) {
  const [url, setUrl] = useState<string>()

  useEffect(() => {
    if (!jpeg) return
    const made = URL.createObjectURL(jpeg)
    setUrl(made)
    return () => URL.revokeObjectURL(made)
  }, [jpeg])

  return <div className="photo">{url && <img src={url} alt={alt} />}</div>
}

/** Re-encodes a photo small enough to upload quickly. This also drops the location stored in it. */
async function shrink(photo: File): Promise<Blob> {
  const image = await createImageBitmap(photo)
  const scale = Math.min(1, LONGEST_EDGE / Math.max(image.width, image.height))
  const canvas = document.createElement('canvas')
  canvas.width = Math.round(image.width * scale)
  canvas.height = Math.round(image.height * scale)
  canvas.getContext('2d')!.drawImage(image, 0, 0, canvas.width, canvas.height)
  image.close()
  return new Promise((resolve, reject) => {
    canvas.toBlob(
      (jpeg) => (jpeg ? resolve(jpeg) : reject(new Error('the photo cannot be encoded'))),
      'image/jpeg',
      0.8,
    )
  })
}

/** The list with this text added, unless it is blank or already listed. */
function withItem(items: string[], text: string): string[] {
  const item = text.trim()
  const listed = items.some((other) => other.toLowerCase() === item.toLowerCase())
  return !item || listed ? items : [...items, item]
}

function eatenAt(time: Date): Pick<Meal, 'eaten_at' | 'utc_offset_minutes'> {
  return { eaten_at: time.toISOString(), utc_offset_minutes: -time.getTimezoneOffset() }
}

/** The phone's local time as a datetime-local input holds it. */
function localMinute(iso: string): string {
  const time = new Date(iso)
  const hours = String(time.getHours()).padStart(2, '0')
  const minutes = String(time.getMinutes()).padStart(2, '0')
  return `${localDay(time)}T${hours}:${minutes}`
}

/** The day the database derives from a time and its offset, as YYYY-MM-DD. */
function dayAt(iso: string, utcOffsetMinutes: number): string {
  return new Date(Date.parse(iso) + utcOffsetMinutes * 60_000).toISOString().slice(0, 10)
}
