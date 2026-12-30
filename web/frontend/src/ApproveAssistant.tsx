import { useCallback, useEffect, useState } from 'react'
import type { Send } from './App'
import type exampleAskingAssistant from './askingAssistant.example.json'

/** The name is the assistant's own claim. Only the address is known to be true. */
export type AskingAssistant = typeof exampleAskingAssistant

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
          <p>An assistant asks to read your log.</p>
          <dl>
            <dt>If you approve, access goes to</dt>
            <dd>
              <strong>{assistant.returns_to}</strong>
            </dd>
            <dd>{assistant.return_address}</dd>
            <dt>The name it gives itself, which has not been checked</dt>
            <dd>
              {/* Keeps characters that reverse text from reaching the words around the name. */}
              <bdi>{assistant.name}</bdi>
            </dd>
          </dl>
          <p>
            It will be able to read everything you have logged and will log, your sleep, your
            suspects and your email address, until you revoke it in Settings. It cannot change
            anything.
          </p>
          <p className="notice">
            Anyone can make a link to this page and give any name. Approve only if you have just
            asked your assistant to connect and you know the address above is its own. If someone
            sent you here, close this page.
          </p>
          {problem && <p role="alert">{problem}</p>}
          <button type="button" className="save" disabled={approving} onClick={approve}>
            Approve
          </button>
        </div>
      )}
    </>
  )
}
