import * as React from 'react'
import { Calendar, ChevronDown, X } from 'lucide-react'
import { Popover } from 'radix-ui'
import { DayPicker, type DayButtonProps } from 'react-day-picker'
import { zhCN } from 'react-day-picker/locale/zh-CN'
import { cn } from 'cn'

import { Button } from '@/components/ui/button'

function parseIsoDate(value: string): Date | undefined {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value)
  if (!match) return undefined
  const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]))
  return Number.isNaN(date.getTime()) ? undefined : date
}

function formatIsoDate(date: Date): string {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

const DAY_PICKER_CLASS_NAMES = {
  root: 'relative p-3 text-xs text-ink select-none',
  months: 'relative flex flex-col',
  month: 'flex flex-col gap-1.5',
  month_caption: 'flex h-8 items-center justify-center text-sm font-medium text-ink',
  caption_label: '',
  nav: 'absolute top-0 right-0 flex h-8 items-center gap-0.5',
  button_previous:
    'inline-flex size-7 items-center justify-center rounded-lg text-ink-2 transition-colors duration-150 ease-out outline-none hover:bg-canvas hover:text-ink focus-visible:ring-2 focus-visible:ring-brand/40 disabled:pointer-events-none disabled:opacity-40',
  button_next:
    'inline-flex size-7 items-center justify-center rounded-lg text-ink-2 transition-colors duration-150 ease-out outline-none hover:bg-canvas hover:text-ink focus-visible:ring-2 focus-visible:ring-brand/40 disabled:pointer-events-none disabled:opacity-40',
  chevron: 'size-3.5',
  month_grid: 'border-collapse',
  weekdays: '',
  weekday: 'h-7 w-8 pb-1 text-center text-2xs font-medium text-ink-3',
  weeks: '',
  week: '',
  day: 'size-8 p-0 text-center align-middle',
  hidden: 'invisible',
}

function CalendarDayButton({ day, modifiers, className, ...props }: DayButtonProps) {
  void day
  const ref = React.useRef<HTMLButtonElement>(null)
  React.useEffect(() => {
    if (modifiers.focused) ref.current?.focus()
  }, [modifiers.focused])
  return (
    <button
      ref={ref}
      type="button"
      className={cn(
        'inline-flex size-8 items-center justify-center rounded-lg text-xs tabular-nums transition-colors duration-150 ease-out outline-none',
        'focus-visible:ring-2 focus-visible:ring-brand/40',
        modifiers.selected
          ? 'bg-brand font-medium text-white hover:bg-brand/90'
          : modifiers.today
            ? 'bg-brand-soft font-medium text-brand hover:bg-brand-soft/70'
            : 'text-ink-2 hover:bg-canvas hover:text-ink',
        modifiers.outside && !modifiers.selected && 'text-ink-3/60',
        modifiers.disabled && 'pointer-events-none opacity-40',
        className,
      )}
      {...props}
    />
  )
}

/**
 * 日期筛选器：Radix Popover + react-day-picker 日历面板。
 * 通过 value / onChange 受控，值为 YYYY-MM-DD，传空字符串表示「全部日期」。
 */
function DatePicker({
  className,
  value,
  onChange,
  title,
  'aria-label': ariaLabel = '按日期筛选',
}: {
  className?: string
  value: string
  onChange: (value: string) => void
  title?: string
  'aria-label'?: string
}) {
  const [open, setOpen] = React.useState(false)
  const hasValue = value.length > 0
  const selected = parseIsoDate(value)
  const today = new Date()
  today.setHours(0, 0, 0, 0)

  const applyDate = (date: Date) => {
    onChange(formatIsoDate(date))
    setOpen(false)
  }

  return (
    <div className={cn('inline-flex items-center gap-1', className)}>
      <Popover.Root open={open} onOpenChange={setOpen}>
        <Popover.Trigger asChild>
          <button
            type="button"
            title={title}
            aria-label={ariaLabel}
            className={cn(
              'inline-flex h-8 min-w-[148px] items-center gap-1.5 rounded-lg border border-line bg-white px-2.5 text-xs leading-4 transition-colors duration-150 ease-out outline-none',
              'hover:border-brand-line focus-visible:border-brand focus-visible:ring-2 focus-visible:ring-brand/25',
              'data-[state=open]:border-brand data-[state=open]:bg-canvas',
              hasValue ? 'border-brand-line bg-brand-soft/40 text-brand' : 'text-ink',
            )}
          >
            <Calendar className="size-3.5 shrink-0 text-ink-3" aria-hidden="true" />
            <span className={cn('flex-1 text-left', hasValue ? 'mono tabular-nums' : 'text-ink-3')}>
              {hasValue ? value : '选择日期'}
            </span>
            <ChevronDown className="size-3.5 shrink-0 text-ink-3" aria-hidden="true" />
          </button>
        </Popover.Trigger>
        <Popover.Portal>
          <Popover.Content
            align="start"
            sideOffset={4}
            className="z-50 w-auto overflow-hidden rounded-xl border border-hairline bg-white shadow-lg shadow-black/10 outline-none"
          >
            <DayPicker
              mode="single"
              locale={zhCN}
              weekStartsOn={1}
              showOutsideDays
              selected={selected}
              defaultMonth={selected ?? today}
              onSelect={(date) => {
                if (date) applyDate(date)
              }}
              classNames={DAY_PICKER_CLASS_NAMES}
              components={{ DayButton: CalendarDayButton }}
            />
            <div className="flex items-center justify-between gap-2 border-t border-hairline px-3 py-2">
              <Button type="button" variant="ghost" size="xs" onClick={() => applyDate(today)}>
                今天
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="xs"
                disabled={!hasValue}
                onClick={() => {
                  onChange('')
                  setOpen(false)
                }}
              >
                全部日期
              </Button>
            </div>
          </Popover.Content>
        </Popover.Portal>
      </Popover.Root>
      {hasValue && (
        <button
          type="button"
          title="清除日期筛选"
          aria-label="清除日期筛选"
          onClick={() => onChange('')}
          className="inline-flex size-8 items-center justify-center rounded-lg text-ink-3 transition-colors duration-150 ease-out outline-none hover:bg-canvas hover:text-ink focus-visible:ring-2 focus-visible:ring-brand/40"
        >
          <X className="size-3.5" aria-hidden="true" />
        </button>
      )}
    </div>
  )
}

export { DatePicker }
