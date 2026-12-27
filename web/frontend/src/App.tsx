import type { Session, SupabaseClient } from '@supabase/supabase-js'
import { useCallback, useEffect, useState } from 'react'
import { BrowserRouter, Link, Navigate, NavLink, Route, Routes } from 'react-router'
import { ApproveAssistant } from './ApproveAssistant'
import { GutCheck } from './GutCheck'
import { EditMeal, NewMeal } from './Meal'
import { Settings } from './Settings'
import { rememberPage, returnToPage } from './signInReturn'
import { Suspects } from './Suspects'
import { Today } from './Today'
import type { OnSaveEndedAway } from './useSave'
import { WeeklyCheckIn } from './WeeklyCheckIn'

export type Auth = Pick<
  SupabaseClient['auth'],
  'getSession' | 'initialize' | 'onAuthStateChange' | 'signInWithOAuth' | 'signOut'
>

/** Asks the server as the signed-in user. undefined when no answer came. */
export type Send = (path: string, init?: RequestInit) => Promise<Response | undefined>

export function App({ auth }: { auth: Auth }) {
  // undefined until the stored session has been read.
  const [session, setSession] = useState<Session | null>()
  const [signInError, setSignInError] = useState<string>()

  useEffect(() => {
    // Reports a sign-in that Google or Supabase sent back with an error.
    void auth.initialize().then(({ error }) => setSignInError(error?.message))
    const { data } = auth.onAuthStateChange((_event, current) => {
      // Before the router reads the address.
      if (current) returnToPage()
      setSession(current)
    })
    return () => data.subscription.unsubscribe()
  }, [auth])

  if (session === undefined) return null
  if (session === null) {
    return <SignIn auth={auth} error={signInError} onError={setSignInError} />
  }
  return <Shell key={session.user.id} auth={auth} session={session} />
}

function SignIn(props: { auth: Auth; error?: string; onError: (message?: string) => void }) {
  async function signIn() {
    rememberPage()
    const { error } = await props.auth.signInWithOAuth({
      provider: 'google',
      options: {
        redirectTo: `${window.location.origin}/`,
        // Otherwise Google signs the same account in again after the app refused it.
        queryParams: { prompt: 'select_account' },
      },
    })
    props.onError(error?.message)
  }

  return (
    <main className="welcome">
      <h1>gut-tracker</h1>
      <p>A private log of food, drinks and gut symptoms, to find what sets them off.</p>
      {props.error && <p role="alert">Sign-in failed: {props.error}</p>}
      <button type="button" onClick={signIn}>
        Sign in with Google
      </button>
    </main>
  )
}

function Shell({ auth, session }: { auth: Auth; session: Session }) {
  const [unreachable, setUnreachable] = useState(false)
  const [refused, setRefused] = useState(false)
  // Saves that ended when their form was no longer shown, and whether the last one worked.
  const [savesAway, setSavesAway] = useState({ count: 0, saved: true })
  const [awayNoticeShown, setAwayNoticeShown] = useState(false)

  const onSaveEndedAway = useCallback<OnSaveEndedAway>((saved) => {
    setSavesAway(({ count }) => ({ count: count + 1, saved }))
    setAwayNoticeShown(true)
  }, [])
  // Picked on Today, for the form of a new meal.
  const [photo, setPhoto] = useState<File>()

  const send = useCallback<Send>(
    async (path, init) => {
      // The rendered token may have expired while the phone slept; this one is refreshed first.
      const { data } = await auth.getSession()
      if (!data.session) return undefined
      const headers = new Headers(init?.headers)
      headers.set('Authorization', `Bearer ${data.session.access_token}`)
      const response = await fetch(path, {
        ...init,
        headers,
        signal: init?.signal ?? AbortSignal.timeout(15_000),
      }).catch(() => undefined)
      if (response?.status === 401) await auth.signOut({ scope: 'local' })
      if (response?.ok) setUnreachable(false)
      return response
    },
    [auth],
  )

  // Checks once per start that the server still accepts the session.
  useEffect(() => {
    async function check() {
      const response = await send('/api/me')
      if (response?.status === 403) setRefused(true)
      else if (!response?.ok && response?.status !== 401) setUnreachable(true)
    }
    void check()
  }, [send])

  if (refused) {
    return (
      <main className="welcome">
        <h1>gut-tracker</h1>
        <p role="alert">{session.user.email} has no access to this app.</p>
        <button type="button" onClick={() => auth.signOut({ scope: 'local' })}>
          Use another account
        </button>
      </main>
    )
  }
  return (
    <BrowserRouter>
      <header>
        <span className="email">{session.user.email}</span>
        <Link to="/settings">Settings</Link>
        <button type="button" onClick={() => auth.signOut({ scope: 'local' })}>
          Sign out
        </button>
      </header>
      <main>
        {unreachable && (
          <p role="alert">The server cannot be reached. Check your connection and reopen the app.</p>
        )}
        {awayNoticeShown && (
          <div className="away-notice">
            {savesAway.saved ? (
              <p role="status">Your entry was saved.</p>
            ) : (
              <p role="alert">
                The server did not confirm your last save. Check the log on Today, and enter it again
                if it is missing.
              </p>
            )}
            <button type="button" onClick={() => setAwayNoticeShown(false)}>
              OK
            </button>
          </div>
        )}
        <Routes>
          <Route
            path="/"
            element={<Today send={send} savesAway={savesAway.count} onPhoto={setPhoto} />}
          />
          <Route
            path="/meals/new"
            element={
              photo ? (
                <NewMeal send={send} onSaveEndedAway={onSaveEndedAway} photo={photo} />
              ) : (
                <Navigate to="/" replace />
              )
            }
          />
          <Route
            path="/meals/:id"
            element={<EditMeal send={send} onSaveEndedAway={onSaveEndedAway} />}
          />
          <Route path="/suspects" element={<Suspects send={send} savesAway={savesAway.count} />} />
          <Route
            path="/gut-check/*"
            element={<GutCheck send={send} onSaveEndedAway={onSaveEndedAway} />}
          />
          <Route
            path="/weekly-check-in"
            element={<WeeklyCheckIn send={send} onSaveEndedAway={onSaveEndedAway} />}
          />
          <Route path="/approve-assistant" element={<ApproveAssistant send={send} />} />
          <Route path="/settings" element={<Settings send={send} />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
      <nav aria-label="Main">
        <NavLink to="/" end>
          Today
        </NavLink>
        <NavLink to="/suspects">Suspects</NavLink>
      </nav>
    </BrowserRouter>
  )
}
