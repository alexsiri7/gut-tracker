import { type FormEvent, useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import type { Send } from './App'
import { Choices } from './Choices'
import { localDay } from './days'
import { type OnSaveEndedAway, useSave } from './useSave'

type Portion = 'small' | 'medium' | 'large'

/** What the user can save of a meal. */
type MealDetails = {
  /** null when the user has not named it. */
  name: string | null
  foods: string[]
  ingredients: string[]
  eaten_at: string
  utc_offset_minutes: number
  /** null when it is not known. */
  portion: Portion | null
  /** Recognised, but not looked at by the user yet. */
  unchecked_foods: string[]
  unchecked_ingredients: string[]
  /** Likely, but a photo cannot show them. They do not count as eaten. */
  unconfirmed_ingredients: string[]
  /** The name or the portion was recognised, and the user has not looked at it yet. */
  unchecked_name_or_portion: boolean
  /** Saved before its photo was recognised, which fills it in later. */
  awaiting_recognition: boolean
  /** What the user removed while awaiting recognition, which does not restore it. */
  removed_items: string[]
}

export type Meal = MealDetails & {
  id: string
  /** How many of its foods are a coffee or a glass of water. The database counts them. */
  coffees: number
  glasses_of_water: number
}

/** What a photo shows, as the server recognised it. */
type Dish = Pick<Meal, 'name' | 'portion' | 'foods'> & {
  visible_ingredients: string[]
  hidden_ingredients: string[]
}
type Recognition = Dish | 'running' | 'failed'

/** A meal saved under another day than the phone's, which Today therefore does not list. */
export type SavedElsewhere = { id: string; day: string }

const LONGEST_EDGE = 1600
// The limits of the meals table.
const LONGEST_TEXT = 100
const MOST_ITEMS = 50
export const RECOGNITION_TIMEOUT = 60_000

const PORTIONS: { value: Portion | null; label: string }[] = [
  { value: 'small', label: 'Small' },
  { value: 'medium', label: 'Medium' },
  { value: 'large', label: 'Large' },
  { value: null, label: 'Not set' },
]

type Props = { send: Send; onSaveEndedAway: OnSaveEndedAway }

export function NewMeal({ photo, ...props }: Props & { photo: File }) {
  const { send } = props
  const [meal] = useState<Meal>(() => ({
    id: crypto.randomUUID(),
    name: null,
    foods: [],
    ingredients: [],
    ...eatenAt(new Date()),
    portion: null,
    unchecked_foods: [],
    unchecked_ingredients: [],
    unconfirmed_ingredients: [],
    unchecked_name_or_portion: false,
    awaiting_recognition: false,
    removed_items: [],
    coffees: 0,
    glasses_of_water: 0,
  }))
  const [jpeg, setJpeg] = useState<Blob>()
  const [unreadable, setUnreadable] = useState(false)
  const [recognition, setRecognition] = useState<Recognition>('running')

  useEffect(() => {
    shrink(photo).then(setJpeg, () => setUnreadable(true))
  }, [photo])

  useEffect(() => {
    if (!jpeg) return
    const closed = new AbortController()
    async function recognise() {
      const response = await send('/api/recognitions', {
        method: 'POST',
        headers: { 'Content-Type': 'image/jpeg' },
        body: jpeg,
        signal: AbortSignal.any([closed.signal, AbortSignal.timeout(RECOGNITION_TIMEOUT)]),
      })
      const dish: Dish | 'failed' = response?.ok
        ? await response.json().catch(() => 'failed')
        : 'failed'
      if (!closed.signal.aborted) setRecognition(dish)
    }
    void recognise()
    return () => closed.abort()
  }, [send, jpeg])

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
  return (
    <MealForm
      {...props}
      title="New meal"
      meal={meal}
      newPhoto={jpeg ?? 'preparing'}
      recognition={recognition}
    />
  )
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
    recognition?: Recognition
  },
) {
  const { send, meal, newPhoto, recognition } = props
  const shown = accepted(meal)
  const [name, setName] = useState(meal.name ?? '')
  const [eaten, setEaten] = useState(() => localMinute(meal.eaten_at))
  const [foods, setFoods] = useState(shown.foods)
  const [ingredients, setIngredients] = useState(shown.ingredients)
  const [portion, setPortion] = useState(meal.portion)
  const [likely, setLikely] = useState(meal.unconfirmed_ingredients)
  // What the user took out of a list or answered no to.
  const [removed, setRemoved] = useState(meal.removed_items)
  // Text typed in an "Add" field that is not in its list yet. Saving includes it.
  const [nextFood, setNextFood] = useState('')
  const [nextIngredient, setNextIngredient] = useState('')
  const { save, saving, unconfirmed } = useSave(props.onSaveEndedAway)
  const questions = newItems(likely, ingredients, removed)
  const awaiting = recognition === 'running' || meal.awaiting_recognition

  useEffect(() => {
    if (typeof recognition === 'object') fillIn(recognition)
  }, [recognition])

  /** Adds what was recognised to what the user has entered by now, as the database does later. */
  function fillIn(dish: Dish) {
    setName((entered) => (entered.trim() ? entered : (dish.name ?? '')))
    setPortion((picked) => picked ?? dish.portion)
    setFoods([...foods, ...newItems(dish.foods, withItem(foods, nextFood), removed)])
    const listed = withItem(ingredients, nextIngredient)
    const visible = newItems(dish.visible_ingredients, listed, removed)
    setIngredients([...ingredients, ...visible])
    setLikely(newItems(dish.hidden_ingredients, [...listed, ...visible], removed))
  }

  async function putPhoto(jpeg: Blob) {
    const response = await send(`/api/meals/${meal.id}/photo`, {
      method: 'PUT',
      headers: { 'Content-Type': 'image/jpeg' },
      body: jpeg,
    })
    return response?.ok ?? false
  }

  async function putMeal(details: MealDetails) {
    const response = await send(...mealRequest({ ...meal, ...details }))
    return response?.ok ?? false
  }

  function saveMeal() {
    // Unless the user changes it, the time keeps its offset, and so its day, in another time zone.
    const { eaten_at, utc_offset_minutes } =
      eaten === localMinute(meal.eaten_at) ? meal : eatenAt(new Date(eaten))
    const allIngredients = withItem(ingredients, nextIngredient)
    const details: MealDetails = {
      name: name.trim() || null,
      foods: withItem(foods, nextFood),
      ingredients: allIngredients,
      eaten_at,
      utc_offset_minutes,
      portion,
      unchecked_foods: [],
      unchecked_ingredients: [],
      unconfirmed_ingredients: newItems(questions, allIngredients, []),
      unchecked_name_or_portion: false,
      awaiting_recognition: awaiting,
      removed_items: awaiting ? removed : [],
    }
    const putAll = async () =>
      (!(newPhoto instanceof Blob) || (await putPhoto(newPhoto))) && (await putMeal(details))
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
        <p role="status">{statusText(meal, recognition)}</p>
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
        <Choices
          title="Portion"
          layout="ratings"
          options={PORTIONS}
          picked={portion}
          onPick={setPortion}
        />
        <Items
          label="Add food"
          items={foods}
          full={foods.length >= MOST_ITEMS}
          onItems={setFoods}
          onRemoved={(food) => setRemoved(withItem(removed, food))}
          next={nextFood}
          onNext={setNextFood}
        />
        <Items
          label="Add ingredient"
          items={ingredients}
          full={ingredients.length + questions.length >= MOST_ITEMS}
          onItems={setIngredients}
          onRemoved={(ingredient) => setRemoved(withItem(removed, ingredient))}
          next={nextIngredient}
          onNext={setNextIngredient}
        />
        {questions.length > 0 && <p>The photo cannot show these. Did the meal contain them?</p>}
        {questions.map((ingredient) => (
          <div key={ingredient} role="group" aria-label={`${ingredient}?`} className="question">
            <span>{ingredient}?</span>
            <button type="button" onClick={() => setIngredients([...ingredients, ingredient])}>
              Yes
            </button>
            <button type="button" onClick={() => setRemoved([...removed, ingredient])}>
              No
            </button>
          </div>
        ))}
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
  full: boolean
  onItems: (items: string[]) => void
  onRemoved: (item: string) => void
  next: string
  onNext: (text: string) => void
}) {
  const { items, full } = props

  function add(event: FormEvent) {
    event.preventDefault()
    props.onItems(withItem(items, props.next))
    props.onNext('')
  }

  // By position, since a meal lists each of its coffees.
  function remove(position: number) {
    props.onItems(items.filter((_, other) => other !== position))
    props.onRemoved(items[position]!)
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
        {items.map((item, position) => (
          <li key={position}>
            {item}
            <button
              type="button"
              aria-label={`Remove ${item}`}
              onClick={() => remove(position)}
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

/** The suggestions that are neither listed nor removed, as many as there is room for. */
function newItems(suggested: string[], listed: string[], removed: string[]): string[] {
  const known = new Set([...listed, ...removed].map((item) => item.toLowerCase()))
  return suggested
    .filter((item) => !known.has(item.toLowerCase()))
    .slice(0, Math.max(0, MOST_ITEMS - listed.length))
}

/** The meal once the user has looked at what was recognised in it. */
export function accepted(meal: Meal): Meal {
  return {
    ...meal,
    foods: [...meal.foods, ...meal.unchecked_foods],
    ingredients: [...meal.ingredients, ...meal.unchecked_ingredients],
    unchecked_foods: [],
    unchecked_ingredients: [],
    unchecked_name_or_portion: false,
  }
}

export function isUnchecked(meal: Meal): boolean {
  const items = meal.unchecked_foods.length + meal.unchecked_ingredients.length
  return items > 0 || meal.unchecked_name_or_portion
}

/** The request that replaces a saved meal with this one. */
export function mealRequest({ id, coffees: _, glasses_of_water: __, ...details }: Meal) {
  const init: RequestInit = {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(details satisfies MealDetails),
  }
  return [`/api/meals/${id}`, init] as const
}

function statusText(meal: Meal, recognition?: Recognition): string {
  if (recognition === 'running') return 'Recognising the photo. You can save already.'
  if (recognition === 'failed') return 'The photo could not be recognised. Add foods by hand.'
  if (recognition?.foods.length === 0) return 'No food was recognised. Add foods by hand.'
  if (meal.awaiting_recognition) return 'Foods will be filled in later.'
  return isUnchecked(meal) ? 'Not checked yet. Saving accepts these.' : ''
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
