import { CircleHelp } from 'lucide-react'
import type { ReactNode } from 'react'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { cn } from '@/lib/utils'

interface HintBadgeProps {
  content: ReactNode
  label?: string
  className?: string
}

export function HintBadge({ content, label = '查看说明', className }: HintBadgeProps) {
  if (!content) return null
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          type="button"
          aria-label={label}
          className={cn(
            'inline-flex size-8 shrink-0 items-center justify-center rounded-full text-ink-3 transition-colors duration-150 ease-out hover:bg-canvas hover:text-brand focus-visible:bg-canvas focus-visible:text-brand focus-visible:ring-2 focus-visible:ring-brand/40 focus-visible:outline-none',
            className,
          )}
        >
          <CircleHelp className="size-3.5" aria-hidden="true" />
        </button>
      </TooltipTrigger>
      <TooltipContent side="top" align="center">
        {content}
      </TooltipContent>
    </Tooltip>
  )
}
