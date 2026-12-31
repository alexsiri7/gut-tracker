import { useCallback, useEffect, useState } from 'react'
import type { Send } from './App'
import { getList } from './getList'

type Assistant = { id: string; name: string; approved_at: string }

/** The assistants that can read the log, and how to connect one. */
export function Assistants({ send }: { send: Send }) {
  // undefined until loaded.
  const [assistants, setAssistants] = useState<Assistant[] | 'failed'>()
  const [revoking, setRevoking] = useState(false)
  const [unrevoked, setUnrevoked] = useState<string>()

  const load = useCallback(async () => {
    const loaded = await getList<Assistant>(send, '/api/assistants')
    setAssistants(loaded ?? 'failed')
    return loaded
  }, [send])

  useEffect(() => {
    void load()
  }, [load])

  async function revoke({ id, name }: Assistant) {
    setUnrevoked(undefined)
    setRevoking(true)
    await send(`/api/assistants/${id}`, { method: 'DELETE' })
    const now = await load()
    if (now?.some((assistant) => assistant.id === id)) {
      setUnrevoked(name)
    }
    setRevoking(false)
  }

  return (
    <>
      <p>
        An AI assistant can read your log, sleep and suspects once you approve it. To connect one,
        add this address to it as an MCP server:
      </p>
      <p className="address">{window.location.origin}/mcp</p>
      {unrevoked !== undefined && (
        <p role="alert">
          <bdi>{unrevoked}</bdi> could not be revoked. Try again.
        </p>
      )}
      {assistants === 'failed' && (
        <>
          <p>Your connected assistants could not be loaded.</p>
          <button type="button" onClick={load}>
            Try again
          </button>
        </>
      )}
      {assistants !== 'failed' &&
        assistants?.map((assistant) => (
          <div key={assistant.id} className="assistant">
            <p>
              <bdi>{assistant.name}</bdi>, approved {new Date(assistant.approved_at).toLocaleString()}
            </p>
            <button type="button" disabled={revoking} onClick={() => revoke(assistant)}>
              Revoke <bdi>{assistant.name}</bdi>
            </button>
          </div>
        ))}
    </>
  )
}
