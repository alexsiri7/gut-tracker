import type { AuthChangeEvent, Session } from '@supabase/supabase-js'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { App, type Auth } from './App'

const SESSION: Session = {
  access_token: 'token',
  refresh_token: 'refresh',
  token_type: 'bearer',
  expires_in: 3600,
  user: {
    id: '1',
    email: 'a@example.com',
    app_metadata: {},
    user_metadata: {},
    aud: 'authenticated',
    created_at: '2026-01-01T00:00:00Z',
  },
}

function open(path: string, session: Session | null) {
  window.history.replaceState(null, '', path)
  let notify: (event: AuthChangeEvent, session: Session | null) => void = () => {}
  const auth: Auth = {
    initialize: async () => ({ error: null }),
    onAuthStateChange: (callback: typeof notify) => {
      notify = callback
      void Promise.resolve().then(() => notify('INITIAL_SESSION', session))
      return { data: { subscription: { id: '1', callback, unsubscribe: () => {} } } }
    },
    signInWithOAuth: vi.fn(),
    signOut: async () => {
      notify('SIGNED_OUT', null)
      return { error: null }
    },
  }
  render(<App auth={auth} />)
}

function serverAnswers(answer: () => Promise<Response>) {
  const fetch = vi.fn(answer)
  vi.stubGlobal('fetch', fetch)
  return fetch
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

test.each(['/', '/suspects'])('signed out, %s shows only sign-in', async (path) => {
  const fetch = serverAnswers(async () => new Response('{}'))
  open(path, null)
  await screen.findByRole('button', { name: 'Sign in with Google' })
  expect(screen.queryByRole('navigation')).toBeNull()
  expect(fetch).not.toHaveBeenCalled()
})

test('signed in, both tabs show', async () => {
  const fetch = serverAnswers(async () => new Response('{}'))
  open('/', SESSION)
  await screen.findByRole('heading', { name: 'Today' })
  expect(fetch).toHaveBeenCalledWith('/api/me', { headers: { Authorization: 'Bearer token' } })
  screen.getByRole('link', { name: 'Suspects' }).click()
  await screen.findByRole('heading', { name: 'Suspects' })
  expect(screen.queryByRole('alert')).toBeNull()
})

test('a session the server refuses returns to sign-in', async () => {
  serverAnswers(async () => new Response('{}', { status: 401 }))
  open('/', SESSION)
  await screen.findByRole('button', { name: 'Sign in with Google' })
})

test.each([
  ['an outage', async () => new Response('{}', { status: 503 })],
  ['no network', () => Promise.reject(new TypeError('offline'))],
])('%s keeps the shell and says so', async (_name, answer) => {
  serverAnswers(answer)
  open('/', SESSION)
  await screen.findByRole('alert')
  screen.getByRole('heading', { name: 'Today' })
})
