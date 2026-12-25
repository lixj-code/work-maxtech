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

export function inputFolderLabel(app: AppSpec): string {
  if (app.template === 'download') return '外部采集'
  return app.input_folder || '未指定'
}

export function outputFolderLabel(app: AppSpec): string {
  return app.output_dir_name || 'outputs'
}

/** 老前端卡片用 data_sources 表示工作簿页签/数据来源，这里沿用该口径。 */
export function tabCount(app: AppSpec): number {
  return app.data_sources.length
}
