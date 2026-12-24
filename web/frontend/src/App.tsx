import type { Session, SupabaseClient } from '@supabase/supabase-js'
import { useEffect, useState } from 'react'
import { BrowserRouter, Navigate, NavLink, Route, Routes } from 'react-router'

export type Auth = Pick<
  SupabaseClient['auth'],
  'initialize' | 'onAuthStateChange' | 'signInWithOAuth' | 'signOut'
>

export function App({ auth }: { auth: Auth }) {
  // undefined until the stored session has been read.
  const [session, setSession] = useState<Session | null>()
  const [signInError, setSignInError] = useState<string>()

  useEffect(() => {
    // Reports a sign-in that Google or Supabase sent back with an error.
    void auth.initialize().then(({ error }) => setSignInError(error?.message))
    const { data } = auth.onAuthStateChange((_event, current) => setSession(current))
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
    const { error } = await props.auth.signInWithOAuth({
      provider: 'google',
      options: { redirectTo: `${window.location.origin}/` },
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

  // Checks once per start that the server still accepts the session.
  useEffect(() => {
    async function check() {
      const response = await fetch('/api/me', {
        headers: { Authorization: `Bearer ${session.access_token}` },
      }).catch(() => undefined)
      if (response?.status === 401) await auth.signOut({ scope: 'local' })
      else setUnreachable(!response?.ok)
    }
    void check()
    // A refreshed token is the same session, so it needs no new check.
  }, [auth])

  return (
    <BrowserRouter>
      <header>
        <span className="email">{session.user.email}</span>
        <button type="button" onClick={() => auth.signOut({ scope: 'local' })}>
          Sign out
        </button>
      </header>
      <main>
        {unreachable && (
          <p role="alert">The server cannot be reached. Check your connection and reopen the app.</p>
        )}
        <Routes>
          <Route path="/" element={<Tab title="Today" empty="Nothing logged yet." />} />
          <Route path="/suspects" element={<Tab title="Suspects" empty="No suspects yet." />} />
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

function Tab({ title, empty }: { title: string; empty: string }) {
  return (
    <>
      <h1>{title}</h1>
      <p>{empty}</p>
    </>
  )
}
