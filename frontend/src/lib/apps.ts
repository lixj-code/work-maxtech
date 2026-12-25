import type { AppSpec } from '@/api/types'

export interface AppGroup {
  category: string
  apps: AppSpec[]
}

export function sortApps(apps: AppSpec[]): AppSpec[] {
  return [...apps].sort(
    (left, right) => left.order - right.order || left.name.localeCompare(right.name, 'zh-CN'),
  )
}

export function groupApps(apps: AppSpec[]): AppGroup[] {
  const groups = new Map<string, AppSpec[]>()
  for (const app of sortApps(apps)) {
    const category = app.category.trim() || '其他'
    const bucket = groups.get(category)
    if (bucket) {
      bucket.push(app)
    } else {
      groups.set(category, [app])
    }
  }
  return Array.from(groups.entries()).map(([category, groupApps]) => ({
    category,
    apps: groupApps,
  }))
}

export function findApp(apps: AppSpec[] | undefined, id: string | undefined): AppSpec | undefined {
  if (!apps || !id) return undefined
  return apps.find((app) => app.id === id)
}

