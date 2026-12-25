import type { Send } from './App'

/** undefined when the server did not give the list. */
export async function getList<Entry>(send: Send, path: string): Promise<Entry[] | undefined> {
  const response = await send(path)
  return response?.ok ? response.json().catch(() => undefined) : undefined
}
