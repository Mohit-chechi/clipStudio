/** 75 seconds becomes "1:15". */
export function formatTime(seconds: number): string {
  const total = Math.max(0, Math.round(seconds))
  const minutes = Math.floor(total / 60)
  return `${minutes}:${String(total % 60).padStart(2, '0')}`
}

/** A date in Indian time, for example "26 Dec, 7:30 pm". */
export function formatDate(iso: string): string {
  const hasZone = /Z$|[+-]\d\d:?\d\d$/.test(iso)
  return new Intl.DateTimeFormat('en-IN', {
    timeZone: 'Asia/Kolkata',
    day: 'numeric',
    month: 'short',
    hour: 'numeric',
    minute: '2-digit',
  }).format(new Date(hasZone ? iso : `${iso}Z`))
}
