import { useRef, useState } from 'react'
import type { Send } from './App'
import { daysBetween, localDay } from './days'

const MOST_DAYS = 366

// A full export, or deleting many photos, takes far longer than other requests.
const longRequest = () => AbortSignal.timeout(15 * 60_000)

/** Takes the user's data out of the app, or deletes it. */
export function YourData({ send, onDeleted }: { send: Send; onDeleted: () => void }) {
  const [first, setFirst] = useState(() => {
    const day = new Date()
    day.setDate(day.getDate() - 27)
    return localDay(day)
  })
  const [last, setLast] = useState(() => localDay(new Date()))
  const [working, setWorking] = useState<string>()
  const [problem, setProblem] = useState<string>()
  const confirmation = useRef<HTMLDialogElement>(null)
  const days = first && last ? daysBetween(first, last) + 1 : undefined
  const tooLong = days !== undefined && days > MOST_DAYS
  const validSpan = days !== undefined && Number.isFinite(days) && days >= 1 && days <= MOST_DAYS

  async function save(path: string, fileName: string) {
    setProblem(undefined)
    setWorking('Exporting… Keep the app open.')
    const response = await send(path, { signal: longRequest() })
    // This also fails when the server breaks off a file it cannot complete.
    const file = response?.ok ? await response.blob().catch(() => undefined) : undefined
    if (file) download(file, fileName)
    else setProblem('The export failed, so nothing was saved. Try again.')
    setWorking(undefined)
  }

  async function deleteEverything() {
    confirmation.current?.close()
    setProblem(undefined)
    setWorking('Deleting everything… Keep the app open.')
    const response = await send('/api/everything', { method: 'DELETE', signal: longRequest() })
    if (response?.ok) return onDeleted()
    setProblem(
      'The server did not confirm that everything was deleted. Tap Delete everything to try again.',
    )
    setWorking(undefined)
  }

  return (
    <>
      {working && <p role="status">{working}</p>}
      {problem && <p role="alert">{problem}</p>}
      <fieldset disabled={working !== undefined}>
        <p>
          Get a text file of your log and suspects to attach to a chat with an AI assistant. It has no
          photos.
        </p>
        <div className="dates">
          <label>
            From
            <input type="date" value={first} onChange={(event) => setFirst(event.target.value)} />
          </label>
          <label>
            To
            <input type="date" value={last} onChange={(event) => setLast(event.target.value)} />
          </label>
        </div>
        {tooLong && <p>Export 1 to {MOST_DAYS} days at a time.</p>}
        <button
          type="button"
          disabled={!validSpan}
          onClick={() =>
            save(
              `/api/export/chat?first_day=${first}&last_day=${last}`,
              `gut-tracker-${first}-to-${last}.txt`,
            )
          }
        >
          Export for chat
        </button>
        <p>Get all your data, with your photos, as a zip file.</p>
        <button
          type="button"
          onClick={() => save('/api/export/everything', `gut-tracker-${localDay(new Date())}.zip`)}
        >
          Export everything
        </button>
        <p>Delete all your data for good.</p>
        <button type="button" onClick={() => confirmation.current?.showModal()}>
          Delete everything
        </button>
      </fieldset>
      <dialog ref={confirmation} aria-labelledby="delete-everything">
        <h2 id="delete-everything">Delete everything?</h2>
        <p>
          This deletes all your entries, photos, measurements and imported sleep. It cannot be undone.
        </p>
        <p>
          It also disconnects Google Health and revokes every AI assistant. Your account stays, so you
          can sign in and start again.
        </p>
        <p>If you turned photo recognition off, it is on again afterwards.</p>
        <div className="actions">
          <button type="button" onClick={() => confirmation.current?.close()}>
            Cancel
          </button>
          <button type="button" onClick={deleteEverything}>
            Delete everything
          </button>
        </div>
      </dialog>
    </>
  )
}

function download(file: Blob, name: string) {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(file)
  link.download = name
  link.click()
  // The browser may still be reading it.
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000)
}
