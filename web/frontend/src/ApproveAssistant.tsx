import { useCallback, useEffect, useState } from 'react'
import type { Send } from './App'

type AskingAssistant = { name: string; returns_to: string }

/** Where an assistant sends the user to ask for access. The query says who asks. */
export function ApproveAssistant({ send }: { send: Send }) {
  // undefined until loaded.
  const [assistant, setAssistant] = useState<AskingAssistant | 'invalid' | 'failed'>()
  const [approving, setApproving] = useState(false)
  const [problem, setProblem] = useState<string>()

  const load = useCallback(async () => {
    const response = await send(`/api/assistants/request${window.location.search}`)
    if (response?.status === 422) return setAssistant('invalid')
    const loaded = response?.ok ? await response.json().catch(() => undefined) : undefined
    setAssistant(loaded ?? 'failed')
  }, [send])

  useEffect(() => {
    void load()
  }, [load])

  async function approve() {
    setProblem(undefined)
    setApproving(true)
    const response = await send('/api/assistants', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(Object.fromEntries(new URLSearchParams(window.location.search))),
    })
    const approved = response?.ok ? await response.json().catch(() => undefined) : undefined
    if (approved) {
      window.location.assign(approved.redirect_to)
      return
    }
    setProblem('The assistant could not be approved. Try again.')
    setApproving(false)
  }

  return (
    <>
      <h1>Connect an assistant</h1>
      {assistant === 'invalid' && (
        <p role="alert">This request is not valid. Connect again from the assistant.</p>
      )}
      {assistant === 'failed' && (
        <>
          <p>The request could not be loaded.</p>
          <button type="button" onClick={load}>
            Try again
          </button>
        </>
      )}
      {typeof assistant === 'object' && (
        <div className="request">
          <p>
            An assistant that calls itself <strong>{assistant.name}</strong> asks to read your log.
            Your answer goes to <strong>{assistant.returns_to}</strong>.
          </p>
          <p>
            It will be able to read everything you have logged and will log, your sleep, your
            suspects and your email address, for 90 days, unless you revoke it in Settings before
            then. It cannot change anything.
          </p>
          <p>Approve it only if you have just asked it to connect. Otherwise close this page.</p>
          {problem && <p role="alert">{problem}</p>}
          <button type="button" className="save" disabled={approving} onClick={approve}>
            Approve
          </button>
        </div>
      )}
    </>
  )
}
