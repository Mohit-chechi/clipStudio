import { cn } from 'cn'

interface ChoiceGroupProps<T extends string | number> {
  label: string
  value: T
  options: { value: T; label: string; hint?: string }[]
  onChange: (value: T) => void
}

export function ChoiceGroup<T extends string | number>({
  label,
  value,
  options,
  onChange,
}: ChoiceGroupProps<T>) {
  return (
    <fieldset>
      <legend className="mb-2 text-small font-medium text-ink">{label}</legend>
      <div className="flex flex-wrap gap-2">
        {options.map((option) => (
          <label
            key={option.value}
            className={cn(
              'flex min-h-11 cursor-pointer flex-col justify-center rounded-control border px-4 py-2',
              'transition-colors has-focus-visible:ring-3 has-focus-visible:ring-ring/50',
              option.value === value
                ? 'border-violet bg-violet/20 text-ink'
                : 'border-input text-ink-muted hover:text-ink',
            )}
          >
            <input
              type="radio"
              name={label}
              className="sr-only"
              checked={option.value === value}
              onChange={() => onChange(option.value)}
            />
            <span className="font-medium leading-normal">{option.label}</span>
            {option.hint ? <span className="text-small">{option.hint}</span> : null}
          </label>
        ))}
      </div>
    </fieldset>
  )
}
