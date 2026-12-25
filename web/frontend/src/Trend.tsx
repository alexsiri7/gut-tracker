import { dayText } from './days'
import type { Recorded } from './weeklyMeasures'

const WIDTH = 320
const HEIGHT = 104
const EDGE = 26
const TOP = 28
const BOTTOM = 72
/** So that tiny changes do not look dramatic. */
const SMALLEST_SPAN = 2

/** The values as a line, evenly spaced, each with its date. */
export function Trend(props: { name: string; unit: string; values: Recorded[] }) {
  const { name, unit, values } = props
  const numbers = values.map(({ value }) => value)
  const highest = Math.max(...numbers)
  const lowest = Math.min(...numbers)
  const span = Math.max(highest - lowest, SMALLEST_SPAN)
  const middle = (highest + lowest) / 2

  const points = values.map(({ day, value }, index) => ({
    day,
    value,
    date: dayText(day, { day: 'numeric', month: 'short' }),
    x:
      values.length === 1
        ? WIDTH / 2
        : EDGE + (index * (WIDTH - 2 * EDGE)) / (values.length - 1),
    y: (TOP + BOTTOM) / 2 - ((value - middle) / span) * (BOTTOM - TOP),
  }))
  const label = points.map(({ date, value }) => `${date} ${value} ${unit}`).join(', ')

  return (
    <svg
      className="trend"
      viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
      role="img"
      aria-label={`${name}: ${label}`}
    >
      <polyline points={points.map(({ x, y }) => `${x},${y}`).join(' ')} />
      {points.map(({ day, value, date, x, y }) => (
        <g key={day}>
          <circle cx={x} cy={y} r="4" />
          <text x={x} y={y - 10}>
            {value}
          </text>
          <text x={x} y={HEIGHT - 6}>
            {date}
          </text>
        </g>
      ))}
    </svg>
  )
}
