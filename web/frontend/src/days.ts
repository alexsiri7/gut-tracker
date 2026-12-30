/** The phone's calendar date, as YYYY-MM-DD. */
export function localDay(time: Date): string {
  const month = String(time.getMonth() + 1).padStart(2, '0')
  const date = String(time.getDate()).padStart(2, '0')
  return `${time.getFullYear()}-${month}-${date}`
}

/** The phone's local time as a datetime-local input holds it. */
export function localMinute(iso: string): string {
  const time = new Date(iso)
  const hours = String(time.getHours()).padStart(2, '0')
  const minutes = String(time.getMinutes()).padStart(2, '0')
  return `${localDay(time)}T${hours}:${minutes}`
}

/** A time of day, worded for the phone. */
export function clockText(time: string): string {
  return new Date(time).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

/** From one YYYY-MM-DD to another. Both parse as UTC, so clock changes do not matter. */
export function daysBetween(from: string, to: string): number {
  return (Date.parse(to) - Date.parse(from)) / 86_400_000
}

/** An entry's UTC time and the phone's UTC offset then, in minutes east of UTC. */
export function stampOf(time = new Date()): { at: string; utc_offset_minutes: number } {
  return { at: time.toISOString(), utc_offset_minutes: -time.getTimezoneOffset() || 0 }
}

/** The day the database derives from a time and its offset, as YYYY-MM-DD. */
export function dayAt(iso: string, utcOffsetMinutes: number): string {
  return new Date(Date.parse(iso) + utcOffsetMinutes * 60_000).toISOString().slice(0, 10)
}

/** Words a YYYY-MM-DD in the phone's language. */
export function dayText(day: string, options: Intl.DateTimeFormatOptions): string {
  return new Date(day).toLocaleDateString([], { ...options, timeZone: 'UTC' })
}
