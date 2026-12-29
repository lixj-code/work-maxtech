import { runStatusLabel, runStatusTone, type RunStatusTone } from '@/lib/run'
import { cn } from 'cn'

const TONE_CLASS: Record<RunStatusTone, string> = {
  neutral: 'border-hairline bg-canvas text-ink-3',
  info: 'border-brand-line bg-brand-soft text-brand',
  ok: 'border-ok/25 bg-ok-soft text-ok',
  danger: 'border-danger/25 bg-danger-soft text-danger',
}

interface RunStatusBadgeProps {
  status: string
  className?: string
}

export function RunStatusBadge({ status, className }: RunStatusBadgeProps) {
  const tone = runStatusTone(status)
  const active = status === 'queued' || status === 'running'
  return (
    <span
      className={cn(
        'inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2 py-0.5 text-2xs font-medium leading-4',
        TONE_CLASS[tone],
        className,
      )}
    >
      <span
        className={cn('size-1.5 rounded-full bg-current', active && 'animate-pulse')}
        aria-hidden="true"
      />
      {runStatusLabel(status)}
    </span>
  )
}
