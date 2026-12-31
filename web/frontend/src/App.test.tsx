import { AuthError, type AuthChangeEvent, type Session } from '@supabase/supabase-js'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { App, type Auth } from './App'
import { type CheckIn, dayOfMarkedLoss } from './weeklyMeasures'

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

/** Answers the requests to /api/drinks with `drinks`, and has nothing else logged. */
function serverWithDrinks(drinks: (path: string, init: RequestInit) => Response) {
  return serverAnswers(async (path, init) => {
    if (path.startsWith('/api/drinks')) return drinks(path, init)
    return new Response(path === '/api/me' ? '{}' : '[]')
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
  // Sign-in remembers the page.
  sessionStorage.clear()
  localStorage.clear()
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

test('signing in from any page returns to the root', async () => {
  const signInWithOAuth = vi.fn(async () => ({
    data: { provider: 'google' as const, url: 'https://google.example' },
    error: null,
  }))
  open('/suspects', null, { signInWithOAuth })

  ;(await screen.findByRole('button', { name: 'Sign in with Google' })).click()

  expect(signInWithOAuth).toHaveBeenCalledExactlyOnceWith(
    expect.objectContaining({
      provider: 'google',
      options: expect.objectContaining({ redirectTo: `${window.location.origin}/` }),
    }),
  )
})

test('signing in from the page an assistant opened comes back to it', async () => {
  const query = '?client_id=c&redirect_uri=r&code_challenge=x'
  const asked = { name: 'Claude', returns_to: 'claude.example' }
  const fetch = serverAnswers(
    async (path) =>
      new Response(path.startsWith('/api/assistants') ? JSON.stringify(asked) : '[]'),
  )
  open(`/approve-assistant${query}`, null, {
    signInWithOAuth: async () => ({
      data: { provider: 'google', url: 'https://google.example' },
      error: null,
    }),
  })
  ;(await screen.findByRole('button', { name: 'Sign in with Google' })).click()
  cleanup()

  open('/', SESSION)
  await button('Approve')
  screen.getByText('claude.example')
  expect(fetch.mock.calls.map(([path]) => path)).toContain(`/api/assistants/request${query}`)
  cleanup()

  open('/', SESSION)
  await screen.findByRole('heading', { name: 'Today' })
})

test('an approval that fails says so and can be repeated', async () => {
  serverAnswers(async (_path, init) =>
    init.method === 'POST'
      ? new Response('{}', { status: 503 })
      : new Response(JSON.stringify({ name: 'Claude', returns_to: 'claude.example' })),
  )
  open('/approve-assistant?client_id=c', SESSION)
  ;(await button('Approve')).click()
  await screen.findByRole('alert')
  await button('Approve')
})

test('an assistant that could not be revoked stays listed and says so', async () => {
  const assistant = { id: 'a1', name: 'Claude', approved_at: '2026-03-01T08:10:00Z' }
  let revoked = false
  serverAnswers(async (path, init) => {
    if (init.method === 'DELETE') return new Response('{}', { status: revoked ? 200 : 503 })
    if (path === '/api/assistants') return new Response(JSON.stringify(revoked ? [] : [assistant]))
    return new Response('{}')
  })
  open('/settings', SESSION)
  ;(await button('Revoke Claude')).click()
  expect((await screen.findByRole('alert')).textContent).toContain('Claude could not be revoked')
  revoked = true
  ;(await button('Revoke Claude')).click()
  await waitFor(() => expect(screen.queryByRole('button', { name: 'Revoke Claude' })).toBeNull())
  expect(screen.queryByRole('alert')).toBeNull()
})

test('photo recognition stays as it was and says so when the change fails', async () => {
  let enabled = true
  let works = false
  serverAnswers(async (path, init) => {
    if (path === '/api/photo-recognition' && init.method === 'PUT') {
      if (!works) return new Response(null, { status: 503 })
      enabled = JSON.parse(String(init.body)).enabled
      return new Response(null, { status: 204 })
    }
    if (path === '/api/photo-recognition') return new Response(JSON.stringify({ enabled }))
    return new Response(path === '/api/assistants' ? '[]' : '{}')
  })
  open('/settings', SESSION)
  ;(await button('Turn off photo recognition')).click()
  expect((await screen.findByRole('alert')).textContent).toContain('could not be turned off')
  screen.getByText('Photo recognition is on.')
  works = true
  ;(await button('Turn off photo recognition')).click()
  await screen.findByText(/Photo recognition is off/)
  expect(screen.queryByRole('alert')).toBeNull()
})

test('a saved photo recognition choice whose re-read fails recovers without reporting a save failure', async () => {
  let enabled = true
  let readFails = false
  serverAnswers(async (path, init) => {
    if (path === '/api/photo-recognition' && init.method === 'PUT') {
      enabled = JSON.parse(String(init.body)).enabled
      readFails = true
      return new Response(null, { status: 204 })
    }
    if (path === '/api/photo-recognition') {
      return readFails ? new Response(null, { status: 503 }) : new Response(JSON.stringify({ enabled }))
    }
    return new Response(path === '/api/assistants' ? '[]' : '{}')
  })
  open('/settings', SESSION)
  ;(await button('Turn off photo recognition')).click()
  await screen.findByText('Your choice about photo recognition could not be loaded.')
  expect(screen.queryByRole('alert')).toBeNull()

  readFails = false
  ;(await button('Try again')).click()
  await screen.findByText(/Photo recognition is off/)
  expect(screen.queryByRole('alert')).toBeNull()
})

async function pickMealPhoto(
  answer: (path: string, init: RequestInit) => Promise<Response>,
  check: (fetch: ReturnType<typeof serverAnswers>) => Promise<void>,
) {
  vi.stubGlobal('createImageBitmap', async () => ({ width: 100, height: 100, close: () => {} }))
  const spies = [
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:photo'),
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {}),
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({
      drawImage: () => {},
    } as unknown as CanvasRenderingContext2D),
    vi
      .spyOn(HTMLCanvasElement.prototype, 'toBlob')
      .mockImplementation((callback) => callback(new Blob(['jpeg'], { type: 'image/jpeg' }))),
  ]
  try {
    const fetch = serverAnswers(answer)
    open('/', SESSION)
    const input = await screen.findByLabelText<HTMLInputElement>('Take photo')
    fireEvent.change(input, {
      target: { files: [new File(['jpeg'], 'meal.jpg', { type: 'image/jpeg' })] },
    })
    await check(fetch)
  } finally {
    for (const spy of spies) spy.mockRestore()
  }
}

test('a new meal does not post the photo when recognition is off', async () => {
  await pickMealPhoto(
    async (path) => {
      if (path === '/api/photo-recognition') return new Response(JSON.stringify({ enabled: false }))
      if (path === '/api/recognitions') return new Response(null, { status: 409 })
      return new Response(path === '/api/me' ? '{}' : '[]')
    },
    async (fetch) => {
      await screen.findByText('Photo recognition is off. Add foods by hand.')
      expect(fetch.mock.calls.map(([path]) => path)).not.toContain('/api/recognitions')
      expect(fetch.mock.calls.map(([path]) => path)).toContain('/api/photo-recognition')
    },
  )
})

test('a new meal whose recognition returns 409 says photo recognition is off', async () => {
  await pickMealPhoto(
    async (path, init) => {
      if (path === '/api/photo-recognition') return new Response(null, { status: 503 })
      if (path === '/api/recognitions' && init.method === 'POST') {
        return new Response(null, { status: 409 })
      }
      return new Response(path === '/api/me' ? '{}' : '[]')
    },
    async () => {
      await screen.findByText('Photo recognition is off. Add foods by hand.')
    },
  )
})

test('a deletion the server does not confirm says so and can be repeated', async () => {
  // jsdom has no modal dialogs.
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true
  }
  HTMLDialogElement.prototype.close = function () {
    this.open = false
  }
  let works = false
  const fetch = serverAnswers(async (path, init) => {
    if (init.method === 'DELETE') return new Response(null, { status: works ? 204 : 503 })
    return new Response(path === '/api/assistants' ? '[]' : '{}')
  })
  const deletions = () => fetch.mock.calls.filter(([, init]) => init.method === 'DELETE')
  async function confirmDeletion() {
    ;(await button('Delete everything')).click()
    const dialog = within(await screen.findByRole('dialog'))
    dialog.getByRole('button', { name: 'Delete everything' }).click()
  }
  open('/settings', SESSION)
  ;(await button('Delete everything')).click()
  within(await screen.findByRole('dialog')).getByRole('button', { name: 'Cancel' }).click()
  expect(deletions()).toEqual([])

  await confirmDeletion()
  expect((await screen.findByRole('alert')).textContent).toContain('did not confirm')
  expect(screen.queryByText('Everything was deleted.')).toBeNull()

  works = true
  await confirmDeletion()
  await screen.findByText('Everything was deleted.')
  expect(deletions().map(([path]) => path)).toEqual(['/api/everything', '/api/everything'])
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

test('an account without access is told so and can sign out', async () => {
  serverAnswers(async () => new Response('{}', { status: 403 }))
  open('/', SESSION)
  expect((await screen.findByRole('alert')).textContent).toContain('a@example.com has no access')
  expect(screen.queryByRole('navigation')).toBeNull()
  screen.getByRole('button', { name: 'Use another account' }).click()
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

test('an answer the user did not ask Google for is not used', async () => {
  const fetch = serverAnswers(
    async (path) => new Response(path === '/api/assistants' ? '[]' : '{}'),
  )
  open('/settings?state=forged&code=someone-elses', SESSION)
  expect((await screen.findByRole('alert')).textContent).toContain('could not be connected')
  await screen.findByRole('heading', { name: 'Google Health' })
  expect(fetch.mock.calls.filter(([, init]) => init.method === 'POST')).toEqual([])
})

test('reopened while a tap is loading its result, undo waits for the newest log', async () => {
  const loads: ((drinks: object[]) => void)[] = []
  let tapped = false
  const answer = serverAnswers(async (path, init) => {
    if (path === '/api/drinks' && init.method === 'POST') {
      tapped = true
      return new Response('', { status: 201 })
    }
    if (!path.startsWith('/api/drinks')) return new Response(path === '/api/me' ? '{}' : '[]')
    if (!tapped) return new Response(JSON.stringify([COFFEE]))
    return new Promise((resolve) => {
      loads.push((drinks) => resolve(new Response(JSON.stringify(drinks))))
    })
  })
  open('/', SESSION)
  ;(await button('Add coffee')).click()
  await waitFor(() => expect(loads).toHaveLength(1))
  document.dispatchEvent(new Event('visibilitychange'))
  await waitFor(() => expect(loads).toHaveLength(2))
  loads[0]!([{ ...COFFEE, id: 'c2' }, COFFEE])
  await new Promise((resolve) => setTimeout(resolve, 50))
  expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Undo coffee' }).disabled).toBe(true)
  loads[1]!([{ ...COFFEE, id: 'c2' }, COFFEE])
  ;(await button('Undo coffee')).click()
  await waitFor(() =>
    expect(answer.mock.calls.map(([path]) => path)).toContain('/api/drinks/c2'),
  )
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

/** Holds back the answers to POSTs until told what to answer. Everything else is an empty list. */
function serverThatWaits() {
  let answerWith = (_status: number) => {}
  const answer = new Promise<number>((resolve) => (answerWith = resolve))
  const posted: unknown[] = []
  const fetch = serverAnswers(async (path, init) => {
    if (init.method !== 'POST' || path === '/api/meals/recognition') return new Response('[]')
    posted.push(JSON.parse(String(init.body)))
    return new Response(null, { status: await answer })
  })
  return { fetch, posted, answerWith }
}

const bloating = (name: string) =>
  within(screen.getByRole('radiogroup', { name: 'Bloating' })).getByRole<HTMLInputElement>('radio', {
    name,
  })

test('while a gut check is being saved, its answers cannot change', async () => {
  const { answerWith } = serverThatWaits()
  open('/gut-check', SESSION)
  await screen.findByRole('heading', { name: 'Gut check' })
  bloating('2 Moderate').click()
  ;(await button('Save')).click()
  await waitFor(() => expect(bloating('3 Severe').matches(':disabled')).toBe(true))
  answerWith(201)
  await screen.findByRole('heading', { name: 'Today' })
  expect(screen.queryByText('Your entry was saved.')).toBeNull()
})

test.each([
  { page: 'Suspects', status: 201, says: 'was saved' },
  { page: 'When to see a GP', status: 201, says: 'was saved' },
  { page: 'Suspects', status: 503, says: 'did not confirm' },
])('a gut check whose save ends on $page with $status', async ({ page, status, says }) => {
  const { answerWith } = serverThatWaits()
  open('/gut-check', SESSION)
  await screen.findByRole('heading', { name: 'Gut check' })
  bloating('2 Moderate').click()
  ;(await button('Save')).click()
  screen.getByRole('link', { name: page }).click()
  await screen.findByRole('heading', { name: page })
  answerWith(status)
  await screen.findByText(new RegExp(says))
  screen.getByRole('heading', { name: page })
  ;(await button('OK')).click()
  await waitFor(() => expect(screen.queryByText(new RegExp(says))).toBeNull())
})

test('answers saved from the page on GPs are not offered again', async () => {
  const { answerWith } = serverThatWaits()
  open('/gut-check', SESSION)
  await screen.findByRole('heading', { name: 'Gut check' })
  bloating('2 Moderate').click()
  ;(await button('Save')).click()
  screen.getByRole('link', { name: 'When to see a GP' }).click()
  answerWith(201)
  await screen.findByText('Your entry was saved.')
  ;(await screen.findByRole('link', { name: 'Back to gut check' })).click()
  await screen.findByRole('heading', { name: 'Gut check' })
  expect(bloating('2 Moderate').checked).toBe(false)
})

test('a gut check whose save ends on a new form leaves that form alone', async () => {
  const { answerWith } = serverThatWaits()
  open('/gut-check', SESSION)
  await screen.findByRole('heading', { name: 'Gut check' })
  bloating('2 Moderate').click()
  ;(await button('Save')).click()
  screen.getByRole('link', { name: 'Today' }).click()
  ;(await screen.findByRole('link', { name: 'Gut check' })).click()
  await screen.findByRole('heading', { name: 'Gut check' })
  bloating('3 Severe').click()
  answerWith(201)
  await screen.findByText('Your entry was saved.')
  expect(bloating('3 Severe').checked).toBe(true)
})

test('a gut check whose save ends on Today joins the log', async () => {
  const { fetch, answerWith } = serverThatWaits()
  open('/gut-check', SESSION)
  await screen.findByRole('heading', { name: 'Gut check' })
  bloating('2 Moderate').click()
  ;(await button('Save')).click()
  screen.getByRole('link', { name: 'Today' }).click()
  await screen.findByText('Nothing logged yet.')
  const loads = () => fetch.mock.calls.filter(([path]) => path.startsWith('/api/gut-checks?')).length
  const before = loads()
  answerWith(201)
  await waitFor(() => expect(loads()).toBe(before + 1))
})

test('when only gut checks fail to load, the log says so and drinks still count', async () => {
  serverAnswers(async (path) => {
    if (path.startsWith('/api/gut-checks')) return new Response('', { status: 503 })
    return new Response(path.startsWith('/api/drinks') ? JSON.stringify([COFFEE]) : '[]')
  })
  open('/', SESSION)
  await screen.findByText("Not all of today's log could be loaded.")
  await button('Add coffee')
  await button('Undo coffee')
  expect(screen.getByRole('status', { name: 'Coffees' }).textContent).toBe('1')
  expect(screen.getAllByRole('article')).toHaveLength(1)
})

test('suspects that could not be loaded are not called none, and can be loaded again', async () => {
  let down = true
  const cream = {
    name: 'Cream',
    bad_days_with: 1,
    days_with: 2,
    bad_days_without: 5,
    days_without: 21,
    too_few_days: true,
  }
  serverAnswers(async (path) => {
    if (path !== '/api/suspects') return new Response('{}')
    return down ? new Response('', { status: 503 }) : new Response(JSON.stringify([cream]))
  })
  open('/suspects', SESSION)
  const retry = await button('Try again')
  expect(screen.queryByText(/No suspects yet/)).toBeNull()
  down = false
  retry.click()
  const suspect = within(await screen.findByRole('article', { name: 'Cream' }))
  suspect.getByText(/1 of 2 days with$/)
  suspect.getByText(/5 of 21 days without$/)
  suspect.getByText(/too few days/i)
  expect(screen.queryByRole('button', { name: 'Try again' })).toBeNull()
})

test('a log that could not be loaded is not called empty', async () => {
  serverAnswers(async (path) =>
    path.startsWith('/api/gut-checks') ? new Response('', { status: 503 }) : new Response('[]'),
  )
  open('/', SESSION)
  await screen.findByText("Not all of today's log could be loaded.")
  expect(screen.queryByText('Nothing logged yet.')).toBeNull()
})

test('a gut check keeps its answers through the GP page and a save the server refuses', async () => {
  serverAnswers(async (path) =>
    path === '/api/gut-checks' ? new Response('', { status: 503 }) : new Response('{}'),
  )
  open('/gut-check', SESSION)
  await screen.findByRole('heading', { name: 'Gut check' })
  bloating('2 Moderate').click()
  screen.getByRole('link', { name: 'When to see a GP' }).click()
  ;(await screen.findByRole('link', { name: 'Back to gut check' })).click()
  await screen.findByRole('heading', { name: 'Gut check' })
  expect(bloating('2 Moderate').checked).toBe(true)
  ;(await button('Save')).click()
  expect((await screen.findByRole('alert')).textContent).toContain('did not confirm')
  expect(bloating('2 Moderate').checked).toBe(true)
})

function checkIn(week: string, weight: number | null, waist: number | null): CheckIn {
  return {
    week,
    day: week,
    weight_kg: weight,
    waist_cm: waist,
    measured_at: `${week}T08:00:00Z`,
  }
}

test('a measure skipped this week stays blank, also after a save the server refuses', async () => {
  vi.useFakeTimers({ toFake: ['Date'], now: new Date(2026, 2, 11, 12) })
  const saved = [checkIn('2026-03-09', 83.7, null), checkIn('2026-03-02', 84, 94)]
  const fetch = serverAnswers(async (path, init) => {
    if (init.method === 'PUT') return new Response('', { status: 503 })
    return new Response(JSON.stringify(path === '/api/weekly-measures' ? saved : {}))
  })
  open('/weekly-check-in', SESSION)
  const weight = await screen.findByRole<HTMLInputElement>('spinbutton', { name: 'Weight (kg)' })
  const waist = screen.getByRole<HTMLInputElement>('spinbutton', { name: 'Waist (cm)' })
  expect([weight.value, waist.value]).toEqual(['83.7', ''])
  ;(await button('Lower weight')).click()
  ;(await button('Save')).click()
  expect((await screen.findByRole('alert')).textContent).toContain('did not confirm')
  expect([weight.value, waist.value]).toEqual(['83.6', ''])
  const put = fetch.mock.calls.find(([, init]) => init.method === 'PUT')
  expect(JSON.parse(String(put?.[1].body))).toMatchObject({ weight_kg: 83.6, waist_cm: null })
})

test('a marked loss counts from the weights of the last six months', () => {
  const now = checkIn('2026-09-07', 79.8, null)
  expect(dayOfMarkedLoss([now, checkIn('2026-03-09', 84, null)])).toBe('2026-09-07')
  expect(dayOfMarkedLoss([now, checkIn('2026-03-02', 84, null)])).toBeUndefined()
})

/** The weekly check-in screen, opened on 11 March 2026 with these earlier check-ins. */
function openCheckIn(saved: () => CheckIn[]) {
  vi.useFakeTimers({ toFake: ['Date'], now: new Date(2026, 2, 11, 12) })
  const fetch = serverAnswers(async (path) => {
    if (path === '/api/weekly-measures') return new Response(JSON.stringify(saved()))
    // Today, which follows a save, lists what was logged.
    return new Response(path === '/api/me' ? '{}' : '[]')
  })
  open('/weekly-check-in', SESSION)
  const field = (name: string) => screen.findByRole<HTMLInputElement>('spinbutton', { name })
  return {
    weight: () => field('Weight (kg)'),
    waist: () => field('Waist (cm)'),
    loads: () => fetch.mock.calls.filter(([path]) => path === '/api/weekly-measures'),
    puts: () => fetch.mock.calls.filter(([, init]) => init.method === 'PUT'),
  }
}

function reopenPhone() {
  document.dispatchEvent(new Event('visibilitychange'))
}

test('in a new week, a measure skipped last time starts from its last value', async () => {
  const { weight, waist } = openCheckIn(() => [
    checkIn('2026-03-02', 83.7, null),
    checkIn('2026-02-23', 84, 94),
  ])
  expect((await weight()).value).toBe('83.7')
  expect((await waist()).value).toBe('94')
})

test('left open into the next week, the check-in starts again from that week', async () => {
  const { weight, waist, loads } = openCheckIn(() => [
    checkIn('2026-03-09', 83.7, null),
    checkIn('2026-03-02', 84, 94),
  ])
  await screen.findByText(/You checked in this week/)
  fireEvent.change(await weight(), { target: { value: '83' } })
  reopenPhone()
  await new Promise((resolve) => setTimeout(resolve))
  // Loading again would take the form, and what was typed, off the screen.
  expect(loads()).toHaveLength(1)
  expect((await weight()).value).toBe('83')

  vi.setSystemTime(new Date(2026, 2, 16, 8))
  reopenPhone()
  await waitFor(() => expect(screen.queryByText(/You checked in this week/)).toBeNull())
  expect((await weight()).value).toBe('83.7')
  expect((await waist()).value).toBe('94')
})

test.each([
  ['19.9', '94'],
  ['400.1', '94'],
  ['83.75', '94'],
  ['83.7', '29.9'],
  ['83.7', '300.1'],
  ['83.7', '94.05'],
])('the form refuses a weight of %s with a waist of %s', async (weightText, waistText) => {
  const { weight, waist, puts } = openCheckIn(() => [])
  fireEvent.change(await weight(), { target: { value: '83.7' } })
  fireEvent.change(await waist(), { target: { value: '94' } })
  fireEvent.change(await weight(), { target: { value: weightText } })
  fireEvent.change(await waist(), { target: { value: waistText } })
  ;(await button('Save')).click()
  expect(puts()).toEqual([])

  // A valid Save afterwards is the only request, so the refused one sent none.
  fireEvent.change(await weight(), { target: { value: '83.7' } })
  fireEvent.change(await waist(), { target: { value: '94' } })
  ;(await button('Save')).click()
  await waitFor(() => expect(puts()).toHaveLength(1))
  expect(JSON.parse(String(puts()[0]?.[1].body))).toMatchObject({ weight_kg: 83.7, waist_cm: 94 })
})

test('a check-in with both measures skipped cannot be saved', async () => {
  const { weight } = openCheckIn(() => [])
  await weight()
  expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Save' }).disabled).toBe(true)
})

test('the steppers stop at the limits', async () => {
  const { weight, waist } = openCheckIn(() => [checkIn('2026-03-02', 20, 300)])
  const [weightField, waistField] = [await weight(), await waist()]
  ;(await button('Lower weight')).click()
  ;(await button('Raise waist')).click()
  await new Promise((resolve) => setTimeout(resolve))
  expect([weightField.value, waistField.value]).toEqual(['20', '300'])
})

test('when only check-ins fail to load, Today does not say whether one is due', async () => {
  serverAnswers(async (path) =>
    path === '/api/weekly-measures' ? new Response('', { status: 503 }) : new Response('[]'),
  )
  open('/', SESSION)
  await screen.findByText("Not all of today's log could be loaded.")
  screen.getByRole('link', { name: 'Weekly check-in' })
  await button('Add coffee')
})

const NOTHING_RECOGNISED = {
  portion: null,
  unchecked_foods: [],
  unchecked_ingredients: [],
  unconfirmed_ingredients: [],
  unchecked_name_or_portion: false,
  awaiting_recognition: false,
  removed_items: [],
}

test('a corrected meal keeps its time and offset, and survives a save the server refuses', async () => {
  const meal = {
    id: 'm1',
    name: 'Soup',
    foods: ['Leek'],
    ingredients: ['Onion'],
    eaten_at: '2026-01-01T23:15:42Z',
    // No phone is ever at this offset, so it cannot be the one that runs this test.
    utc_offset_minutes: 61,
    ...NOTHING_RECOGNISED,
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
  expect(screen.getByText(/^Saved in the log of/).textContent).toMatch(/2 January 2026|January 2, 2026/)
  expect(screen.getByRole('link', { name: 'Edit' }).getAttribute('href')).toBe('/meals/m1')
})

const MEAL = {
  id: 'm1',
  name: 'Soup',
  foods: ['Leek'],
  ingredients: [],
  eaten_at: '2026-01-01T12:00:00Z',
  utc_offset_minutes: 0,
  ...NOTHING_RECOGNISED,
}

/** Today with a tapped coffee and one meal, and the changes it asks for. */
function openTodayWith(meal: object) {
  const changes: unknown[] = []
  serverAnswers(async (path, init) => {
    if (init.method === 'PUT') changes.push([path, JSON.parse(String(init.body))])
    if (init.method === 'DELETE') changes.push([path])
    if (path.startsWith('/api/drinks')) return new Response(JSON.stringify([COFFEE]))
    if (path.startsWith('/api/meals?')) return new Response(JSON.stringify([meal]))
    // No photo: Vitest cannot make an object URL from a jsdom Blob, which this body can become.
    if (path === '/api/meals/m1/photo') return new Response('', { status: 404 })
    return new Response(path === '/api/me' ? '{}' : '[]')
  })
  open('/', SESSION)
  return changes
}

test('undo takes one coffee out of a later meal, and leaves the rest unchecked', async () => {
  const recognised = { ...MEAL, unchecked_foods: ['Coffee', 'Cake', 'Coffee'] }
  const eaten_at = '2026-03-01T09:00:00Z'
  const changes = openTodayWith({ ...recognised, eaten_at, id: 'm1', coffees: 2, glasses_of_water: 0 })
  const undo = await button('Undo coffee')
  expect(screen.getByRole('status', { name: 'Coffees' }).textContent).toBe('3')
  undo.click()
  await waitFor(() => expect(changes).toHaveLength(1))
  const { id: _id, ...details } = { ...recognised, eaten_at, unchecked_foods: ['Cake', 'Coffee'] }
  expect(changes).toEqual([['/api/meals/m1', details]])
})

test('undo removes a tapped coffee that is later than the one of a meal', async () => {
  const eaten_at = '2026-03-01T07:00:00Z'
  const changes = openTodayWith({ ...MEAL, eaten_at, foods: ['Coffee'], coffees: 1, glasses_of_water: 0 })
  ;(await button('Undo coffee')).click()
  await waitFor(() => expect(changes).toEqual([['/api/drinks/c1']]))
})

test('a recognised name or portion alone is not checked until the user accepts it', async () => {
  const meal = { ...MEAL, portion: 'large', unchecked_name_or_portion: true }
  const changes = openTodayWith({ ...meal, coffees: 0, glasses_of_water: 0 })
  const accept = await button('Looks right: Soup')
  screen.getByText('Not checked')
  accept.click()
  await waitFor(() => expect(changes).toHaveLength(1))
  const { id: _id, ...details } = { ...meal, unchecked_name_or_portion: false }
  expect(changes).toEqual([['/api/meals/m1', details]])
})

test('undo leaves a recognised name or portion unchecked', async () => {
  const eaten_at = '2026-03-01T09:00:00Z'
  const meal = { ...MEAL, eaten_at, unchecked_foods: ['Coffee'], unchecked_name_or_portion: true }
  const changes = openTodayWith({ ...meal, coffees: 1, glasses_of_water: 0 })
  ;(await button('Undo coffee')).click()
  await waitFor(() => expect(changes).toHaveLength(1))
  const { id: _id, ...details } = { ...meal, unchecked_foods: [] }
  expect(changes).toEqual([['/api/meals/m1', details]])
})

test('a corrected meal the server refuses after the user left says so', async () => {
  let refuse = () => {}
  const refused = new Promise<void>((resolve) => (refuse = resolve))
  serverAnswers(async (path, init) => {
    if (init.method === 'PUT') return refused.then(() => new Response('', { status: 503 }))
    if (path === '/api/meals/m1/photo') return new Response('', { status: 404 })
    return new Response(path === '/api/meals/m1' ? JSON.stringify(MEAL) : '[]')
  })
  open('/meals/m1', SESSION)
  ;(await button('Save')).click()
  await waitFor(() =>
    expect(screen.getByRole('textbox', { name: 'Name' }).matches(':disabled')).toBe(true),
  )
  fireEvent.click(screen.getByRole('link', { name: 'Cancel' }))
  await screen.findByText('Nothing logged yet.')
  refuse()
  expect((await screen.findByRole('alert')).textContent).toContain('did not confirm')
})

test('when only meals fail to load, the log says so and drinks still count', async () => {
  serverAnswers(async (path) =>
    path.startsWith('/api/meals') ? new Response('', { status: 503 }) : new Response('[]'),
  )
  open('/', SESSION)
  await screen.findByText("Not all of today's log could be loaded.")
  expect(screen.queryByText('Nothing logged yet.')).toBeNull()
  await button('Add coffee')
})

test('after a tap whose meals fail to reload, undo still waits for meals', async () => {
  let down = false
  serverAnswers(async (path, init) => {
    if (path === '/api/drinks' && init.method === 'POST') down = true
    else if (down && path.startsWith('/api/meals?')) return new Response('', { status: 503 })
    if (path.startsWith('/api/drinks')) return new Response(JSON.stringify([COFFEE]))
    return new Response(path === '/api/me' ? '{}' : '[]')
  })
  open('/', SESSION)
  ;(await button('Add coffee')).click()
  await button('Try again')
  expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Undo coffee' }).disabled).toBe(true)
})

test('a meal lists at most 50 foods, as the server allows', async () => {
  const foods = Array.from({ length: 49 }, (_, index) => `Food ${index}`)
  serverAnswers(async (path) =>
    path === '/api/meals/m1/photo'
      ? new Response('', { status: 404 })
      : new Response(JSON.stringify({ ...MEAL, foods })),
  )
  open('/meals/m1', SESSION)
  const food = await screen.findByRole<HTMLInputElement>('textbox', { name: 'Add food' })
  expect(food.disabled).toBe(false)
  fireEvent.change(food, { target: { value: 'Bread' } })
  fireEvent.submit(food.form!)
  await screen.findByRole('button', { name: 'Remove Bread' })
  expect(food.disabled).toBe(true)
  screen.getByText('That is the most a meal can list.')
})
