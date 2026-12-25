import type { Send } from './App'

export type GoogleHealth = {
  /** null when the operator has not set up Google Health. */
  client_id: string | null
  connected: boolean
  refused: boolean
  imported_at: string | null
}

const STATE_KEY = 'google-health-state'
const returnAddress = () => `${window.location.origin}/settings`

/** undefined when the server did not say. */
export async function getGoogleHealth(send: Send): Promise<GoogleHealth | undefined> {
  const response = await send('/api/google-health')
  return response?.ok ? response.json().catch(() => undefined) : undefined
}

/** Leaves the app for Google's consent page, which comes back to /settings. */
export function askGoogle(clientId: string) {
  const state = crypto.randomUUID()
  localStorage.setItem(STATE_KEY, state)
  const query = new URLSearchParams({
    client_id: clientId,
    redirect_uri: returnAddress(),
    response_type: 'code',
    scope: 'https://www.googleapis.com/auth/googlehealth.sleep.readonly',
    access_type: 'offline',
    // Google gives a refresh token only with a consent, so an earlier one must not be reused.
    prompt: 'consent',
    state,
  })
  window.location.assign(`https://accounts.google.com/o/oauth2/v2/auth?${query}`)
}

export type GoogleAnswer = { code: string } | 'cancelled' | 'invalid'

/** What Google's consent page sent back. It is given once, since a code works only once. */
export function takeGoogleAnswer(): GoogleAnswer | undefined {
  const answer = new URLSearchParams(window.location.search)
  if (!answer.has('state')) return undefined
  const expected = localStorage.getItem(STATE_KEY)
  localStorage.removeItem(STATE_KEY)
  window.history.replaceState(window.history.state, '', window.location.pathname)
  // Otherwise a link could connect someone else's Google account.
  if (answer.get('state') !== expected) return 'invalid'
  if (answer.get('error') === 'access_denied') return 'cancelled'
  const code = answer.get('code')
  return code ? { code } : 'invalid'
}

export function sendCode(send: Send, code: string) {
  return send('/api/google-health', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ code, redirect_uri: returnAddress() }),
  })
}
