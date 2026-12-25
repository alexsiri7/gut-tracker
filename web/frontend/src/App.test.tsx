import { AuthError, type AuthChangeEvent, type Session } from '@supabase/supabase-js'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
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

function open(path: string, session: Session | null, overrides: Partial<Auth> = {}) {
  window.history.replaceState(null, '', path)
  let notify: (event: AuthChangeEvent, session: Session | null) => void = () => {}
  const auth: Auth = {
    getSession: async () =>
      session ? { data: { session }, error: null } : { data: { session: null }, error: null },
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
    ...overrides,
  }
  render(<App auth={auth} />)
}

function serverAnswers(answer: (path: string, init: RequestInit) => Promise<Response>) {
  const fetch = vi.fn(answer)
  vi.stubGlobal('fetch', fetch)
  return fetch
}

const COFFEE = { id: 'c1', kind: 'coffee', had_at: '2026-03-01T08:10:00Z' }

/** Answers the requests to /api/drinks with `drinks`, and has no meals. */
function serverWithDrinks(drinks: (path: string, init: RequestInit) => Response) {
  return serverAnswers(async (path, init) => {
    if (path.startsWith('/api/drinks')) return drinks(path, init)
    return new Response(path.startsWith('/api/meals') ? '[]' : '{}')
  })
}

async function button(name: string) {
  const found = await screen.findByRole<HTMLButtonElement>('button', { name })
  await waitFor(() => expect(found.disabled).toBe(false))
  return found
}

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

test.each(['/', '/suspects'])('signed out, %s shows only sign-in', async (path) => {
  const fetch = serverAnswers(async () => new Response('{}'))
  open(path, null)
  await screen.findByRole('button', { name: 'Sign in with Google' })
  expect(screen.queryByRole('navigation')).toBeNull()
  expect(fetch).not.toHaveBeenCalled()
})

test('a sign-in sent back with an error says why', async () => {
  open('/', null, { initialize: async () => ({ error: new AuthError('refused') }) })
  expect((await screen.findByRole('alert')).textContent).toContain('refused')
})

test('a sign-in that cannot start says why', async () => {
  open('/', null, {
    signInWithOAuth: async () => ({
      data: { provider: 'google', url: null },
      error: new AuthError('unavailable'),
    }),
  })
  const button = await screen.findByRole('button', { name: 'Sign in with Google' })
  expect(screen.queryByRole('alert')).toBeNull()
  button.click()
  expect((await screen.findByRole('alert')).textContent).toContain('unavailable')
})

test('signed in, both tabs show', async () => {
  const fetch = serverWithDrinks(() => new Response('[]'))
  open('/', SESSION)
  await screen.findByRole('heading', { name: 'Today' })
  await screen.findByText('Nothing logged yet.')
  expect(fetch.mock.calls.map(([path]) => path)).toContain('/api/me')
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

test('requests carry the refreshed token, not the one from the start', async () => {
  const fetch = serverWithDrinks(() => new Response('[]'))
  const refreshed = { ...SESSION, access_token: 'refreshed' }
  open('/', SESSION, {
    getSession: async () => ({ data: { session: refreshed }, error: null }),
  })
  await screen.findByText('Nothing logged yet.')
  for (const [, init] of fetch.mock.calls) {
    expect(new Headers(init.headers).get('Authorization')).toBe('Bearer refreshed')
  }
})

test('a tap the server refuses says so and does not count', async () => {
  serverWithDrinks((_path, init) =>
    init.method === 'POST' ? new Response('', { status: 503 }) : new Response('[]'),
  )
  open('/', SESSION)
  ;(await button('Add coffee')).click()
  expect((await screen.findByRole('alert')).textContent).toContain('did not confirm')
  expect(screen.getByRole('status', { name: 'Coffees' }).textContent).toBe('0')
})

test('after a tap whose result cannot be loaded, undo waits for the log', async () => {
  let down = false
  serverWithDrinks((_path, init) => {
    if (init.method === 'POST') down = true
    else if (down) return new Response('', { status: 503 })
    return new Response(JSON.stringify([COFFEE]))
  })
  open('/', SESSION)
  ;(await button('Add coffee')).click()
  const retry = await button('Try again')
  expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Undo coffee' }).disabled).toBe(true)
  down = false
  retry.click()
  await button('Undo coffee')
})

test('left open past midnight, undo keeps the drink of the day before', async () => {
  vi.useFakeTimers({ toFake: ['Date'], now: new Date(2026, 2, 1, 12) })
  const fetch = serverWithDrinks((path) =>
    new Response(JSON.stringify(path.endsWith('=2026-03-01') ? [COFFEE] : [])),
  )
  open('/', SESSION)
  const undo = await button('Undo coffee')
  vi.setSystemTime(new Date(2026, 2, 2, 7))
  undo.click()
  await screen.findByText('Nothing logged yet.')
  expect(fetch.mock.calls.filter(([, init]) => init.method === 'DELETE')).toEqual([])
})

test('a corrected meal keeps its time and offset, and survives a save the server refuses', async () => {
  const meal = {
    id: 'm1',
    name: 'Soup',
    foods: ['Leek'],
    ingredients: ['Onion'],
    eaten_at: '2026-01-01T23:15:42Z',
    // No phone is ever at this offset, so it cannot be the one that runs this test.
    utc_offset_minutes: 61,
  }
  const saves: unknown[] = []
  serverAnswers(async (path, init) => {
    if (init.method === 'PUT') {
      saves.push([path, JSON.parse(String(init.body))])
      return new Response(null, { status: saves.length === 1 ? 503 : 204 })
    }
    if (path === '/api/meals/m1') return new Response(JSON.stringify(meal))
    if (path === '/api/meals/m1/photo') return new Response('', { status: 404 })
    return new Response(path === '/api/me' ? '{}' : '[]')
  })
  open('/meals/m1', SESSION)
  const food = await screen.findByRole<HTMLInputElement>('textbox', { name: 'Add food' })
  fireEvent.change(food, { target: { value: 'Bread' } })
  ;(await button('Save')).click()
  expect((await screen.findByRole('alert')).textContent).toContain('did not confirm')
  expect(food.value).toBe('Bread')
  ;(await button('Save')).click()
  await screen.findByRole('heading', { name: 'Today' })
  const { id: _id, ...details } = { ...meal, foods: ['Leek', 'Bread'] }
  expect(saves).toEqual([
    ['/api/meals/m1', details],
    ['/api/meals/m1', details],
  ])
  // It counts on 2 January 2026, which Today does not list.
  expect(screen.getByRole('link', { name: 'Edit' }).getAttribute('href')).toBe('/meals/m1')
})
