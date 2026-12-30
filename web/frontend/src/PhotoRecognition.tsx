import { useCallback, useEffect, useState } from 'react'
import type { Send } from './App'

/** undefined when the server did not say. */
export async function getPhotoRecognition(send: Send): Promise<boolean | undefined> {
  const response = await send('/api/photo-recognition')
  if (!response?.ok) return undefined
  const choice: unknown = await response.json().catch(() => undefined)
  if (typeof choice === 'object' && choice !== null && 'enabled' in choice) {
    return typeof choice.enabled === 'boolean' ? choice.enabled : undefined
  }
  return undefined
}

/** Explains how meal photos are recognised, and lets the user turn that off or on. */
export function PhotoRecognition({ send }: { send: Send }) {
  // undefined until loaded.
  const [enabled, setEnabled] = useState<boolean | 'failed'>()
  const [saving, setSaving] = useState(false)
  const [problem, setProblem] = useState<string>()

  const load = useCallback(async () => {
    setProblem(undefined)
    const loaded = await getPhotoRecognition(send)
    setEnabled(loaded ?? 'failed')
    return loaded
  }, [send])

  useEffect(() => {
    void load()
  }, [load])

  async function set(next: boolean) {
    setProblem(undefined)
    setSaving(true)
    await send('/api/photo-recognition', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ enabled: next }),
    })
    const now = await load()
    if (now !== undefined && now !== next) {
      setProblem(`Photo recognition could not be turned ${next ? 'on' : 'off'}. Try again.`)
    }
    setSaving(false)
  }

  return (
    <>
      <p>
        When you pick a photo of a meal, the app sends it to an outside AI service to fill in the
        foods. The service is Requesty, which uses a Google AI model, in the EU. It gets the photo
        and whatever is visible in it, but not its location, your name or anything from your log.
      </p>
      {problem && <p role="alert">{problem}</p>}
      {enabled === 'failed' && (
        <>
          <p>Your choice about photo recognition could not be loaded.</p>
          <button type="button" onClick={load}>
            Try again
          </button>
        </>
      )}
      {enabled === true && (
        <>
          <p>Photo recognition is on.</p>
          <button type="button" disabled={saving} onClick={() => set(false)}>
            Turn off photo recognition
          </button>
          <p>Turning it off does not take back photos already sent.</p>
        </>
      )}
      {enabled === false && (
        <>
          <p>
            Photo recognition is off. Your photos stay in your log, and you add foods by hand.
          </p>
          <button type="button" disabled={saving} onClick={() => set(true)}>
            Turn on photo recognition
          </button>
        </>
      )}
    </>
  )
}
