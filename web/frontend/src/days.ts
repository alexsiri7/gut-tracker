/** The phone's calendar date, as YYYY-MM-DD. */
export function localDay(time: Date): string {
  const month = String(time.getMonth() + 1).padStart(2, '0')
  const date = String(time.getDate()).padStart(2, '0')
  return `${time.getFullYear()}-${month}-${date}`
}

/** A time of day, worded for the phone. */
export function clockText(time: string): string {
  return new Date(time).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

/** From one YYYY-MM-DD to another. Both parse as UTC, so clock changes do not matter. */
export function daysBetween(from: string, to: string): number {
  return (Date.parse(to) - Date.parse(from)) / 86_400_000
}

/** Words a YYYY-MM-DD in the phone's language. */
export function dayText(day: string, options: Intl.DateTimeFormatOptions): string {
  return new Date(day).toLocaleDateString([], { ...options, timeZone: 'UTC' })
}
