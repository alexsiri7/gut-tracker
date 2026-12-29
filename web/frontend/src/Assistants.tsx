import { useCallback, useEffect, useState } from 'react'
import type { Send } from './App'
import { getList } from './getList'

type Assistant = {
  id: string
  name: string
  approved_at: string
  last_used_at: string | null
  access_ends_at: string
}

/** Approved assistants, and how to connect one. */
export function Assistants({ send }: { send: Send }) {
  // undefined until loaded.
  const [assistants, setAssistants] = useState<Assistant[] | 'failed'>()
  const [revoking, setRevoking] = useState(false)
  const [problem, setProblem] = useState<string>()

  const load = useCallback(async () => {
    const loaded = await getList<Assistant>(send, '/api/assistants')
    setAssistants(loaded ?? 'failed')
    return loaded
  }, [send])

  useEffect(() => {
    void load()
  }, [load])

  async function revoke({ id, name }: Assistant) {
    setProblem(undefined)
    setRevoking(true)
    await send(`/api/assistants/${id}`, { method: 'DELETE' })
    const now = await load()
    if (now?.some((assistant) => assistant.id === id)) {
      setProblem(`${name} could not be revoked. Try again.`)
    }
    setRevoking(false)
  }

  return (
    <>
      <p>
        An AI assistant can read your log, sleep and suspects for 90 days after you approve it. To
        connect one, add this address to it as an MCP server:
      </p>
      <p className="address">{window.location.origin}/mcp</p>
      {problem && <p role="alert">{problem}</p>}
      {assistants === 'failed' && (
        <>
          <p>Your connected assistants could not be loaded.</p>
          <button type="button" onClick={load}>
            Try again
          </button>
        </>
      )}
      {assistants !== 'failed' &&
        assistants?.map((assistant) => {
          const endsAt = new Date(assistant.access_ends_at)
          const ended = endsAt.getTime() <= Date.now()
          return (
            <div key={assistant.id} className="assistant">
              <p>
                {assistant.name}, approved {new Date(assistant.approved_at).toLocaleString()}
              </p>
              <p>
                {assistant.last_used_at
                  ? `Last used ${new Date(assistant.last_used_at).toLocaleString()}.`
                  : 'No use recorded.'}
              </p>
              <p>
                {ended
                  ? `Access ended ${endsAt.toLocaleString()}. To use it again, connect it again from the assistant.`
                  : `Access ends ${endsAt.toLocaleString()}.`}
              </p>
              <button type="button" disabled={revoking} onClick={() => revoke(assistant)}>
                Revoke {assistant.name}
              </button>
            </div>
          )
        })}
    </>
  )
}
