import { useCallback, useEffect, useState } from 'react'
import type { Send } from './App'
import {
  getPhotoRecognition,
  type PhotoRecognitionChoice,
  setPhotoRecognition,
} from './photoRecognition'

/** Tells where meal photos go, and lets the user stop that. */
export function RecognitionSetting({ send }: { send: Send }) {
  // undefined until loaded, null when it could not be.
  const [choice, setChoice] = useState<PhotoRecognitionChoice | null>()
  const [changing, setChanging] = useState(false)
  const [unchanged, setUnchanged] = useState(false)

  const load = useCallback(async () => {
    const loaded = await getPhotoRecognition(send)
    setChoice(loaded ?? null)
    return loaded
  }, [send])

  useEffect(() => void load(), [load])

  async function change(enabled: boolean) {
    setUnchanged(false)
    setChanging(true)
    await setPhotoRecognition(send, { enabled })
    const now = await load()
    setUnchanged(now?.enabled !== enabled)
    setChanging(false)
  }

  return (
    <>
      <p>
        The app can send your meal photos to an outside AI service, which recognises the food. The
        service is Requesty, with a Google AI model, in the EU. It gets the photo without its
        location, and nothing else about you.
      </p>
      {unchanged && <p role="alert">Photo recognition could not be changed. Try again.</p>}
      {choice === null && (
        <>
          <p>Whether photo recognition is on could not be loaded.</p>
          <button type="button" onClick={load}>
            Try again
          </button>
        </>
      )}
      {choice && (
        <>
          <p role="status">
            {choice.enabled
              ? 'Photo recognition is on.'
              : 'Photo recognition is off. Add foods by hand.'}
          </p>
          <button type="button" disabled={changing} onClick={() => change(!choice.enabled)}>
            {choice.enabled ? 'Turn off photo recognition' : 'Turn on photo recognition'}
          </button>
          {choice.enabled && (
            <p>
              If you turn it off, you add foods by hand. Photos already sent cannot be taken back.
            </p>
          )}
        </>
      )}
    </>
  )
}
