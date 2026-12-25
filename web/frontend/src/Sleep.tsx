import { useCallback, useRef, useState } from 'react'
import type { Send } from './App'
import { clockText, localDay } from './days'
import { getList } from './getList'
import { askGoogle, getGoogleHealth, type GoogleHealth } from './googleHealth'
import { useLoadWhenShown } from './useLoadWhenShown'

type Night = { started_at: string; ended_at: string; minutes_asleep: number }

/** The night that ended on the phone's current day. */
export function Sleep({ send }: { send: Send }) {
  // undefined until loaded, null when it could not be.
  const [loaded, setLoaded] = useState<{ night?: Night; google: GoogleHealth } | null>()
  const latestLoad = useRef(0)

  const load = useCallback(async () => {
    const thisLoad = ++latestLoad.current
    const [nights, google] = await Promise.all([
      getList<Night>(send, `/api/sleep?day=${localDay(new Date())}`),
      getGoogleHealth(send),
    ])
    if (thisLoad !== latestLoad.current) return
    setLoaded(nights && google ? { night: nights[0], google } : null)
  }, [send])
  useLoadWhenShown(load)

  const night = loaded?.night
  const clientId = loaded?.google.client_id
  return (
    <section className="sleep">
      <h2>Sleep</h2>
      <output aria-label="Sleep">{loaded && (night ? asleepText(night) : 'Unknown')}</output>
      {night && (
        <span>
          {clockText(night.started_at)} – {clockText(night.ended_at)}
        </span>
      )}
      {loaded === null && <p>Your sleep could not be loaded.</p>}
      {loaded?.google.refused && (
        <>
          <p>Google Health no longer gives access to your sleep.</p>
          {clientId && (
            <button type="button" onClick={() => askGoogle(clientId)}>
              Reconnect Google Health
            </button>
          )}
        </>
      )}
    </section>
  )
}

function asleepText({ minutes_asleep: minutes }: Night): string {
  return `${Math.floor(minutes / 60)} h ${minutes % 60} min`
}
