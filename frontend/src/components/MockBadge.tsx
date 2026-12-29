import { FlaskConical } from 'lucide-react'

import { useMockActive } from '@/api/source'

export function MockBadge() {
  const mockActive = useMockActive()
  if (!mockActive) return null

  return (
    <span
      className="inline-flex shrink-0 items-center gap-1.5 rounded-full border border-warn/25 bg-warn-soft px-2 py-0.5 text-2xs font-medium leading-4 text-warn"
      title="当前展示内置示例数据（后端不可用或已开启 VITE_USE_MOCK）"
    >
      <FlaskConical size={12} aria-hidden="true" />
      Mock 数据
    </span>
  )
}
