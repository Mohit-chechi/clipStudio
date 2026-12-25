interface ScoreRingProps {
  value: number
  label?: string
  size?: number
}

export function ScoreRing({
  value,
  label = 'Clip potential',
  size = 88,
}: ScoreRingProps) {
  const clamped = Math.max(0, Math.min(100, Math.round(value)))
  const stroke = 8
  const radius = (size - stroke) / 2
  const circumference = 2 * Math.PI * radius
  const dashOffset = circumference - (clamped / 100) * circumference

  const toneClass =
    clamped >= 75
      ? 'stroke-lime'
      : clamped >= 50
        ? 'stroke-cyan'
        : 'stroke-coral'

  return (
    <div className="inline-flex flex-col items-center gap-2">
      <div
        className="relative inline-flex items-center justify-center"
        style={{ width: size, height: size }}
        role="img"
        aria-label={`${label}: ${clamped} out of 100`}
      >
        <svg
          width={size}
          height={size}
          viewBox={`0 0 ${size} ${size}`}
          className="-rotate-90"
        >
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            strokeWidth={stroke}
            className="stroke-elevated"
          />
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            strokeWidth={stroke}
            strokeLinecap="round"
            strokeDasharray={circumference}
            strokeDashoffset={dashOffset}
            className={toneClass}
          />
        </svg>
        <span className="font-heading absolute text-xl font-semibold text-ink tabular-nums">
          {clamped}
        </span>
      </div>
      <span className="text-small text-ink-muted">{label}</span>
    </div>
  )
}
