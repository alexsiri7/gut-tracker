import { createClient } from '@supabase/supabase-js'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import type exampleConfig from './config.example.json'
import './style.css'

const root = createRoot(document.getElementById('root')!)

async function start() {
  const response = await fetch('/api/config')
  if (!response.ok) throw new Error(`/api/config answered ${response.status}`)
  const config: typeof exampleConfig = await response.json()
  const supabase = createClient(config.supabaseUrl, config.supabasePublishableKey, {
    auth: {
      flowType: 'pkce',
      // Sign-in returns to /. Google Health's consent returns to /settings, and its code or error
      // would otherwise be taken for a sign-in's.
      detectSessionInUrl: window.location.pathname === '/',
    },
  })
  root.render(
    <StrictMode>
      <App auth={supabase.auth} />
    </StrictMode>,
  )
}

start().catch((error: unknown) => {
  console.error(error)
  root.render(
    <main className="welcome">
      <h1>gut-tracker</h1>
      <p role="alert">The app could not start. Check your connection and try again.</p>
      <button type="button" onClick={() => window.location.reload()}>
        Retry
      </button>
    </main>,
  )
})
