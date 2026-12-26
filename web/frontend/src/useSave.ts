import { useEffect, useRef, useState } from 'react'
import { type NavigateOptions, useNavigate } from 'react-router'

/** Told of a save that ended when its form was no longer on the screen. */
export type OnSaveEndedAway = (saved: boolean) => void

/** Saves a form, which should be disabled meanwhile, and then returns to Today. */
export function useSave(onSaveEndedAway: OnSaveEndedAway) {
  const navigate = useNavigate()
  const mounted = useRef(true)
  const [saving, setSaving] = useState(false)
  const [unconfirmed, setUnconfirmed] = useState(false)

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  async function save(attempt: () => Promise<boolean>, options?: NavigateOptions) {
    const form = window.location.pathname
    setSaving(true)
    setUnconfirmed(false)
    const saved = await attempt()
    setSaving(false)
    setUnconfirmed(!saved)
    // The user may have gone elsewhere: do not pull them back, and let them know there.
    if (!mounted.current || window.location.pathname !== form) onSaveEndedAway(saved)
    else if (saved) {
      window.scrollTo(0, 0)
      void navigate('/', options)
    }
    return saved
  }

  return { save, saving, unconfirmed }
}
