const KEY = 'return-after-sign-in'

/** Google sends the user back to /, the only address it may, so the page asked for is kept here. */
export function rememberPage() {
  const { pathname, search } = window.location
  if (pathname !== '/') sessionStorage.setItem(KEY, pathname + search)
}

/** Goes back to that page, once. */
export function returnToPage() {
  const page = sessionStorage.getItem(KEY)
  sessionStorage.removeItem(KEY)
  if (page && window.location.pathname === '/') window.history.replaceState(null, '', page)
}
