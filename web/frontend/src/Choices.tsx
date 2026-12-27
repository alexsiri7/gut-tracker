import { useId } from 'react'

/** Radio buttons to pick one value. A value of null stands for no answer. */
export function Choices<Value extends string | number | null>(props: {
  title: string
  layout: 'ratings' | 'types'
  options: { value: Value; label: string }[]
  picked: Value | null
  onPick: (value: Value) => void
}) {
  const id = useId()
  return (
    <section>
      <h2 id={id}>{props.title}</h2>
      <div role="radiogroup" aria-labelledby={id} className={props.layout}>
        {props.options.map(({ value, label }) => (
          <label key={label}>
            <input
              type="radio"
              name={id}
              checked={props.picked === value}
              onChange={() => props.onPick(value)}
            />
            {label}
          </label>
        ))}
      </div>
    </section>
  )
}
