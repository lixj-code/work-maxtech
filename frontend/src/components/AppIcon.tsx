import {
  Boxes,
  ChartColumn,
  Download,
  FileSpreadsheet,
  Merge,
  SlidersHorizontal,
  Table2,
  type LucideIcon,
} from 'lucide-react'

const APP_ICONS: Record<string, LucideIcon> = {
  table: Table2,
  merge: Merge,
  compare: ChartColumn,
  inventory: Boxes,
  download: Download,
  file: FileSpreadsheet,
  sliders: SlidersHorizontal,
}

interface AppIconProps {
  icon: string
  size?: number
  className?: string
}

export function AppIcon({ icon, size = 18, className }: AppIconProps) {
  const Icon = APP_ICONS[icon] ?? Table2
  return <Icon size={size} className={className} aria-hidden="true" />
}
