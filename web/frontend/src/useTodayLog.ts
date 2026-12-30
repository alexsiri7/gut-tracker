import { useCallback, useRef, useState } from 'react'
import type { Send } from './App'
import { localDay } from './days'
import { getList } from './getList'
import type { SavedGutCheck } from './gutCheckModel'
import { type Meal, RECOGNITION_TIMEOUT } from './mealModel'
import { type Drink, type Log, mergedLog } from './todayLog'
import { useLoadWhenShown } from './useLoadWhenShown'
import type { CheckIn } from './weeklyMeasures'

/** Loads today's log on open, return, and saves elsewhere, keeping only the newest load's result. */
export function useTodayLog(send: Send, savesAway: number) {
  const [log, setLog] = useState<Log>()
  const [failed, setFailed] = useState({ drinks: false, meals: false, any: false })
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
    setLog((shown) => mergedLog(shown, day, { drinks, gutChecks, checkIns, meals }))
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

  return { log, failed, load }
}
