import { type FormEvent, useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import type { Send } from './App'
import { Choices } from './Choices'
import { dayAt, localDay } from './days'
import {
  detailsToSave,
  type Dish,
  draftOf,
  emptyMeal,
  isUnchecked,
  type Meal,
  type MealDetails,
  type MealDraft,
  mealRequest,
  MOST_ITEMS,
  type Portion,
  questionsOf,
  RECOGNITION_TIMEOUT,
  type SavedElsewhere,
  withDish,
  withItem,
} from './mealModel'
import { getPhotoRecognition } from './photoRecognition'
import { type OnSaveEndedAway, useSave } from './useSave'

type Recognition = Dish | 'running' | 'failed' | 'off'

const LONGEST_EDGE = 1600
// The limits of the meals table.
const LONGEST_TEXT = 100

const PORTIONS: { value: Portion | null; label: string }[] = [
  { value: 'small', label: 'Small' },
  { value: 'medium', label: 'Medium' },
  { value: 'large', label: 'Large' },
  { value: null, label: 'Not set' },
]

type Props = { send: Send; onSaveEndedAway: OnSaveEndedAway }

export function NewMeal({ photo, ...props }: Props & { photo: File }) {
  const { send } = props
  const [meal] = useState<Meal>(() => emptyMeal())
  const [jpeg, setJpeg] = useState<Blob>()
  const [unreadable, setUnreadable] = useState(false)
  const [recognition, setRecognition] = useState<Recognition>('running')

  useEffect(() => {
    shrink(photo).then(setJpeg, () => setUnreadable(true))
  }, [photo])

  useEffect(() => {
    if (!jpeg) return
    const closed = new AbortController()
    async function recognise(): Promise<Recognition> {
      // Without an answer the photo goes to the server, which sends it on only if it may.
      if ((await getPhotoRecognition(send))?.enabled === false) return 'off'
      if (closed.signal.aborted) return 'failed'
      const response = await send('/api/recognitions', {
        method: 'POST',
        headers: { 'Content-Type': 'image/jpeg' },
        body: jpeg,
        signal: AbortSignal.any([closed.signal, AbortSignal.timeout(RECOGNITION_TIMEOUT)]),
      })
      if (response?.status === 409) return 'off'
      return response?.ok ? response.json().catch(() => 'failed') : 'failed'
    }
    void recognise().then((result) => {
      if (!closed.signal.aborted) setRecognition(result)
    })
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
  const [draft, setDraft] = useState<MealDraft>(() => draftOf(meal))
  const { save, saving, unconfirmed } = useSave(props.onSaveEndedAway)
  const questions = questionsOf(draft)
  const awaiting = recognition === 'running' || meal.awaiting_recognition

  useEffect(() => {
    if (typeof recognition === 'object') {
      setDraft((current) => withDish(current, recognition))
    }
  }, [recognition])

  function set<K extends keyof MealDraft>(field: K, value: MealDraft[K]) {
    setDraft((current) => ({ ...current, [field]: value }))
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
    const details = detailsToSave(meal, draft, awaiting)
    const putAll = async () =>
      (!(newPhoto instanceof Blob) || (await putPhoto(newPhoto))) && (await putMeal(details))
    const day = dayAt(details.eaten_at, details.utc_offset_minutes)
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
            value={draft.name}
            maxLength={LONGEST_TEXT}
            onChange={(event) => set('name', event.target.value)}
          />
        </label>
        <label>
          Eaten at
          <input
            type="datetime-local"
            value={draft.eaten}
            onChange={(event) => set('eaten', event.target.value)}
          />
        </label>
        <Choices
          title="Portion"
          layout="ratings"
          options={PORTIONS}
          picked={draft.portion}
          onPick={(portion) => set('portion', portion)}
        />
        <Items
          label="Add food"
          items={draft.foods}
          full={draft.foods.length >= MOST_ITEMS}
          onItems={(foods) => set('foods', foods)}
          onRemoved={(food) =>
            setDraft((current) => ({ ...current, removed: withItem(current.removed, food) }))
          }
          next={draft.nextFood}
          onNext={(nextFood) => set('nextFood', nextFood)}
        />
        <Items
          label="Add ingredient"
          items={draft.ingredients}
          full={draft.ingredients.length + questions.length >= MOST_ITEMS}
          onItems={(ingredients) => set('ingredients', ingredients)}
          onRemoved={(ingredient) =>
            setDraft((current) => ({ ...current, removed: withItem(current.removed, ingredient) }))
          }
          next={draft.nextIngredient}
          onNext={(nextIngredient) => set('nextIngredient', nextIngredient)}
        />
        {questions.length > 0 && <p>The photo cannot show these. Did the meal contain them?</p>}
        {questions.map((ingredient) => (
          <div key={ingredient} role="group" aria-label={`${ingredient}?`} className="question">
            <span>{ingredient}?</span>
            <button
              type="button"
              onClick={() =>
                setDraft((current) => ({
                  ...current,
                  ingredients: [...current.ingredients, ingredient],
                }))
              }
            >
              Yes
            </button>
            <button
              type="button"
              onClick={() =>
                setDraft((current) => ({
                  ...current,
                  removed: [...current.removed, ingredient],
                }))
              }
            >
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
            disabled={!draft.eaten || newPhoto === 'preparing'}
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

function statusText(meal: Meal, recognition?: Recognition): string {
  if (recognition === 'running') return 'Recognising the photo. You can save already.'
  if (recognition === 'failed') return 'The photo could not be recognised. Add foods by hand.'
  if (recognition === 'off') return 'Photo recognition is off. Add foods by hand.'
  if (recognition?.foods.length === 0) return 'No food was recognised. Add foods by hand.'
  if (meal.awaiting_recognition) return 'Foods will be filled in later.'
  return isUnchecked(meal) ? 'Not checked yet. Saving accepts these.' : ''
}
