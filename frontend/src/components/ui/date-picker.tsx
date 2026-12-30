import * as React from 'react'
import { Calendar } from 'lucide-react'
import { cn } from 'cn'

/**
 * 日期筛选器：基于原生 date input，与现有 Input / Button 语义 token 保持一致。
 * 通过 value / onChange 受控，传空字符串表示「不限日期」。
 */
function DatePicker({
  className,
  value,
  onChange,
  'aria-label': ariaLabel = '按日期筛选',
  ...props
}: Omit<React.ComponentProps<'input'>, 'type' | 'value' | 'onChange'> & {
  value: string
  onChange: (value: string) => void
}) {
  const hasValue = value.length > 0
  return (
    <div className={cn('relative inline-flex items-center', className)}>
      <Calendar
        className="pointer-events-none absolute left-2.5 size-3.5 text-ink-3"
        aria-hidden="true"
      />
      <input
        type="date"
        data-slot="date-picker"
        aria-label={ariaLabel}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className={cn(
          'h-8 w-[152px] rounded-lg border border-line bg-white pr-2.5 pl-8 text-xs leading-4 text-ink transition-colors duration-150 ease-out outline-none',
          'focus-visible:border-brand focus-visible:ring-2 focus-visible:ring-brand/25',
          hasValue ? 'border-brand-line bg-brand-soft/40 text-brand' : 'hover:border-brand-line',
          '[&::-webkit-calendar-picker-indicator]:cursor-pointer [&::-webkit-calendar-picker-indicator]:opacity-60',
        )}
        {...props}
      />
    </div>
  )
}

export { DatePicker }
