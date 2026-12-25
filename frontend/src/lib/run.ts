import type { Run, RunProgress, RunStage } from '@/api/types'

export type RunStatusTone = 'neutral' | 'info' | 'ok' | 'danger'

export function isRunActive(status: string): boolean {
  return status === 'queued' || status === 'running'
}

export function isRunTerminal(status: string): boolean {
  return ['succeeded', 'failed', 'canceled', 'cancelled'].includes(status)
}

export function runStatusLabel(status: string): string {
  switch (status) {
    case 'queued':
      return '排队中'
    case 'running':
      return '运行中'
    case 'succeeded':
      return '已完成'
    case 'failed':
      return '失败'
    case 'canceled':
    case 'cancelled':
      return '已取消'
    default:
      return status || '未知状态'
  }
}

export function runStatusTone(status: string): RunStatusTone {
  switch (status) {
    case 'running':
      return 'info'
    case 'succeeded':
      return 'ok'
    case 'failed':
      return 'danger'
    default:
      return 'neutral'
  }
}

export function stageStatusLabel(status: string): string {
  switch (status) {
    case 'pending':
      return '等待'
    case 'running':
      return '进行中'
    case 'succeeded':
    case 'done':
      return '完成'
    case 'failed':
      return '失败'
    case 'skipped':
      return '跳过'
    case 'canceled':
    case 'cancelled':
      return '已取消'
    default:
      return status || '—'
  }
}

export function runErrorText(error: Run['error']): string {
  if (!error) return ''
  if (typeof error === 'string') return error
  const message = error.message || '处理失败'
  if (error.code) return `[${error.code}] ${message}`
  return message
}

export function runErrorDetail(error: Run['error']): string {
  if (!error || typeof error === 'string') return ''
  if (error.detail === null || error.detail === undefined || error.detail === '') return ''
  return formatUnknown(error.detail)
}

export function formatUnknown(value: unknown, indent = 0): string {
  if (value === null || value === undefined) return ''
  if (typeof value === 'string') return value
  if (typeof value === 'number' || typeof value === 'boolean' || typeof value === 'bigint') {
    return String(value)
  }
  const seen = new WeakSet<object>()
  try {
    return JSON.stringify(
      value,
      (_key, item: unknown) => {
        if (typeof item === 'object' && item !== null) {
          if (seen.has(item)) return '[循环引用]'
          seen.add(item)
        }
        return item
      },
      Math.max(indent, 2),
    )
  } catch {
    return String(value)
  }
}

function clampPercent(value: number): number {
  if (!Number.isFinite(value)) return 0
  return Math.min(100, Math.max(0, value))
}

function stagePercent(stage: RunStage): number {
  if (stage.status === 'succeeded' || stage.status === 'done') return 100
  if (stage.status === 'pending' || stage.status === 'skipped') return 0
  if (typeof stage.percent_in_stage === 'number') return clampPercent(stage.percent_in_stage)
  return 0
}

/** 优先使用后端给的 progress.percent；缺失时按 stages 权重估算。 */
export function progressPercent(run: Run | undefined): number | null {
  if (!run) return null
  const progress: RunProgress | undefined = run.progress
  if (typeof progress?.percent === 'number' && Number.isFinite(progress.percent)) {
    return clampPercent(progress.percent)
  }
  if (run.status === 'succeeded') return 100
  if (run.stages && run.stages.length > 0) {
    const total = run.stages.reduce((sum, stage) => sum + Math.max(stage.weight ?? 1, 0), 0)
    if (total > 0) {
      const done = run.stages.reduce(
        (sum, stage) => sum + (stagePercent(stage) / 100) * Math.max(stage.weight ?? 1, 0),
        0,
      )
      return clampPercent((done / total) * 100)
    }
  }
  if (run.status === 'failed' && progress?.percent === undefined) return null
  return null
}

export function progressLabel(run: Run | undefined): string {
  if (!run) return ''
  return run.progress?.stage_label ?? ''
}

export function isProgressIndeterminate(run: Run | undefined): boolean {
  if (!run) return false
  if (run.progress?.indeterminate) return true
  return run.status === 'running' && progressPercent(run) === null
}

export function logLevelClass(level: string): string {
  const normalized = level.toLowerCase()
  if (normalized === 'error' || normalized === 'fatal') return 'text-red-300'
  if (normalized === 'warn' || normalized === 'warning') return 'text-amber-300'
  if (normalized === 'success') return 'text-emerald-300'
  return 'text-slate-200'
}

export function artifactKindLabel(kind: string): string {
  switch (kind) {
    case 'result':
      return '结果'
    case 'report':
      return '报表'
    case 'log':
      return '日志'
    case 'temp':
      return '临时'
    case 'dir':
    case 'folder':
      return '目录'
    default:
      return kind || '产物'
  }
}
