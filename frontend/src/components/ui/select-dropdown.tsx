import { Check, ChevronDown } from 'lucide-react'
import { Select } from 'radix-ui'
import { cn } from 'cn'

type SelectOption = {
  value: string
  label: string
}

function SelectDropdown({
  value,
  onChange,
  options,
  label,
  triggerClassName,
}: {
  value: string
  onChange: (value: string) => void
  options: SelectOption[]
  label: string
  triggerClassName?: string
}) {
  return (
    <Select.Root value={value} onValueChange={onChange}>
      <Select.Trigger
        aria-label={label}
        className={cn(
          'inline-flex h-8 items-center justify-between gap-2 rounded-lg border border-line bg-white px-2.5 text-xs leading-4 text-ink transition-colors duration-150 ease-out outline-none',
          'hover:border-brand-line focus-visible:border-brand focus-visible:ring-2 focus-visible:ring-brand/25',
          'data-[state=open]:border-brand data-[state=open]:bg-canvas',
          triggerClassName,
        )}
      >
        <Select.Value />
        <Select.Icon>
          <ChevronDown className="size-3.5 text-ink-3" aria-hidden="true" />
        </Select.Icon>
      </Select.Trigger>
      <Select.Portal>
        <Select.Content
          position="popper"
          sideOffset={4}
          className="z-50 min-w-[var(--radix-select-trigger-width)] overflow-hidden rounded-xl border border-hairline bg-white p-1 shadow-lg shadow-black/10"
        >
          <Select.Viewport className="max-h-72">
            {options.map((option) => (
              <Select.Item
                key={option.value}
                value={option.value}
                className={cn(
                  'relative flex cursor-pointer items-center justify-between gap-3 rounded-lg px-2.5 py-1.5 text-xs leading-4 text-ink-2 outline-none select-none',
                  'data-[highlighted]:bg-brand-soft data-[highlighted]:text-brand data-[state=checked]:font-medium data-[state=checked]:text-brand',
                )}
              >
                <Select.ItemText>{option.label}</Select.ItemText>
                <Select.ItemIndicator>
                  <Check className="size-3.5 text-brand" aria-hidden="true" />
                </Select.ItemIndicator>
              </Select.Item>
            ))}
          </Select.Viewport>
        </Select.Content>
      </Select.Portal>
    </Select.Root>
  )
}

export { SelectDropdown }
