import type { Send } from './App'
import { jsonRequest } from './jsonRequest'

export type PhotoRecognitionChoice = { enabled: boolean }

/** undefined when the server did not say. */
export async function getPhotoRecognition(
  send: Send,
): Promise<PhotoRecognitionChoice | undefined> {
  const response = await send('/api/photo-recognition')
  return response?.ok ? response.json().catch(() => undefined) : undefined
}

export function setPhotoRecognition(send: Send, choice: PhotoRecognitionChoice) {
  return send('/api/photo-recognition', jsonRequest('PUT', choice))
}
