/** The phone's calendar date, as YYYY-MM-DD. */
export function localDay(time: Date): string {
  const month = String(time.getMonth() + 1).padStart(2, '0')
  const date = String(time.getDate()).padStart(2, '0')
  return `${time.getFullYear()}-${month}-${date}`
}

/** Words a YYYY-MM-DD in the phone's language. */
export function dayText(day: string, options: Intl.DateTimeFormatOptions): string {
  return new Date(day).toLocaleDateString([], { ...options, timeZone: 'UTC' })
}
