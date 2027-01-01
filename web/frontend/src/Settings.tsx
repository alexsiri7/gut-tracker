import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router'
import type { Send } from './App'
import { Assistants } from './Assistants'
import {
  askGoogle,
  getGoogleHealth,
  type GoogleHealth,
  sendCode,
  takeGoogleAnswer,
} from './googleHealth'
import { RecognitionSetting } from './RecognitionSetting'
import { YourData } from './YourData'

export function Settings({ send }: { send: Send }) {
  const [deleted, setDeleted] = useState(false)

  if (deleted) {
    return (
      <>
        <h1>Settings</h1>
        <p role="status">Everything was deleted.</p>
        <Link to="/">Go to Today</Link>
      </>
    )
  }
  return (
    <>
      <h1>Settings</h1>
      <section className="setting">
        <h2>Photo recognition</h2>
        <RecognitionSetting send={send} />
      </section>
      <section className="setting">
        <h2>Google Health</h2>
        <GoogleHealthSetting send={send} />
      </section>
      <section className="setting">
        <h2>AI assistants</h2>
        <Assistants send={send} />
      </section>
      <section className="setting">
        <h2>Your data</h2>
        <YourData send={send} onDeleted={() => setDeleted(true)} />
      </section>
    </>
  )
}

const NOT_CONNECTED = 'Google Health could not be connected. Try again.'

function GoogleHealthSetting({ send }: { send: Send }) {
  // undefined until loaded, null when it could not be.
  const [google, setGoogle] = useState<GoogleHealth | null>()
  const [changing, setChanging] = useState<string>()
  const [problem, setProblem] = useState<string>()

  const load = useCallback(async () => {
    const loaded = await getGoogleHealth(send)
    setGoogle(loaded ?? null)
    return loaded
  }, [send])

  useEffect(() => {
    async function open() {
      const answer = takeGoogleAnswer()
      if (typeof answer === 'object') {
        setChanging('Connecting and importing your sleep…')
        await sendCode(send, answer.code)
        // The first import can outlast the request, so only the state says whether it worked.
        const now = await load()
        if (now && (!now.connected || now.refused)) setProblem(NOT_CONNECTED)
        setChanging(undefined)
        return
      }
      if (answer === 'cancelled') setProblem('You did not give access, so nothing was changed.')
      if (answer === 'invalid') setProblem(NOT_CONNECTED)
      await load()
    }
    void open()
  }, [send, load])

  async function disconnect() {
    setProblem(undefined)
    setChanging('Disconnecting…')
    await send('/api/google-health', { method: 'DELETE' })
    const now = await load()
    if (now?.connected) setProblem('Google Health could not be disconnected. Try again.')
    setChanging(undefined)
  }

  if (changing) return <p>{changing}</p>
  return (
    <>
      {problem && <p role="alert">{problem}</p>}
      {google === null && (
        <>
          <p>The connection to Google Health could not be loaded.</p>
          <button type="button" onClick={load}>
            Try again
          </button>
        </>
      )}
      {google && <Connection google={google} onDisconnect={disconnect} />}
    </>
  )
}

function Connection({ google, onDisconnect }: { google: GoogleHealth; onDisconnect: () => void }) {
  const { client_id: clientId, connected, refused, imported_at: importedAt } = google
  if (!connected) {
    if (!clientId) return <p>Google Health is not set up for this app.</p>
    return (
      <>
        <p>
          Import when you slept and for how long, every night since your first log entry. The app
          reads your sleep and nothing else.
        </p>
        <button type="button" onClick={() => askGoogle(clientId)}>
          Connect Google Health
        </button>
      </>
    )
  }
  return (
    <>
      {refused && <p>Google Health no longer gives access to your sleep.</p>}
      {importedAt ? (
        <p>Sleep last imported {new Date(importedAt).toLocaleString()}.</p>
      ) : (
        <p>
          No sleep has been imported yet. The import starts with your first log entry, and needs the
          Google Health app set up with the same Google account.
        </p>
      )}
      {refused && clientId && (
        <button type="button" onClick={() => askGoogle(clientId)}>
          Reconnect Google Health
        </button>
      )}
      <button type="button" onClick={onDisconnect}>
        Disconnect Google Health
      </button>
      <p>Nights already imported stay after you disconnect.</p>
    </>
  )
}
