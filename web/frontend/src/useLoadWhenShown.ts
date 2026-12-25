import { useEffect } from 'react'

/** Loads on opening, and again whenever the user comes back to the app. */
export function useLoadWhenShown(load: () => Promise<void>) {
  useEffect(() => {
    function loadIfVisible() {
      if (document.visibilityState === 'visible') void load()
    }
    void load()
    document.addEventListener('visibilitychange', loadIfVisible)
    return () => document.removeEventListener('visibilitychange', loadIfVisible)
  }, [load])
}
