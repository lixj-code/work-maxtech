import { useEffect, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { CircleAlert, CircleCheck, Eye, FolderOpen, LoaderCircle, Square } from 'lucide-react'

import { artifactId, cancelRun, openArtifact, openRunOutput, runAction } from '@/api'
import type { Artifact, Run, RunActionSpec } from '@/api/types'
import { RunStatusBadge } from '@/components/RunStatusBadge'
import { Button } from '@/components/ui/button'
import { fmtBytes, fmtDur } from '@/lib/format'
import {
  artifactKindLabel,
  formatUnknown,
  isProgressIndeterminate,
  isRunActive,
  logLevelClass,
  progressLabel,
  progressPercent,
  runErrorDetail,
  runErrorText,
  stageStatusLabel,
} from '@/lib/run'

type BusyAction =
  | 'cancel'
  | 'output'
  | `artifact-${string}-open`
  | `artifact-${string}-reveal`
  | `action-${string}`

interface Feedback {
  tone: 'ok' | 'danger'
  text: string
}

export interface RunPanelProps {
  run: Run
  className?: string
  /** run_actions 触发新任务后的回调(页面用来把当前 run_id 切到新任务流) */
  onActionRun?: (run: Run) => void
}

function errorText(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback
}

function artifactTitle(artifact: Artifact): string {
  return artifact.filename || artifact.path || artifactId(artifact) || '未命名产物'
}

function artifactSheets(artifact: Artifact): string[] {
  return (artifact.sheets ?? []).map((sheet) => {
    if (typeof sheet === 'string') return sheet
    if (typeof sheet === 'object' && sheet !== null) {
      const record = sheet as Record<string, unknown>
      const name = record.name ?? record.title ?? record.sheet
      if (typeof name === 'string') return name
    }
    return formatUnknown(sheet)
  })
}

export function RunPanel({ run, className, onActionRun }: RunPanelProps) {
  const queryClient = useQueryClient()
  const [busy, setBusy] = useState<BusyAction | null>(null)
  const [feedback, setFeedback] = useState<Feedback | null>(null)
  const logEndRef = useRef<HTMLDivElement>(null)
  const actions = run.actions ?? []

  const artifacts = run.artifacts ?? []
  const logs = run.logs ?? run.recent_logs ?? []
  const stages = run.stages ?? []
  const active = isRunActive(run.status)
  const percent = progressPercent(run)
  const indeterminate = isProgressIndeterminate(run)
  const label = progressLabel(run)
  const error = runErrorText(run.error)
  const errorDetail = runErrorDetail(run.error)
  const warnings = run.warnings ?? []

  useEffect(() => {
    logEndRef.current?.scrollIntoView({ block: 'nearest' })
  }, [logs.length])

  const refreshQueries = async (id: string) => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['run', id] }),
      queryClient.invalidateQueries({ queryKey: ['runs'] }),
    ])
  }

  const handleCancel = async () => {
    setBusy('cancel')
    setFeedback(null)
    try {
      await cancelRun(run.run_id)
      await refreshQueries(run.run_id)
      setFeedback({ tone: 'ok', text: '已发送取消请求' })
    } catch (cause) {
      setFeedback({ tone: 'danger', text: errorText(cause, '取消任务失败') })
    } finally {
      setBusy(null)
    }
  }

  const handleOpenOutput = async () => {
    setBusy('output')
    setFeedback(null)
    try {
      await openRunOutput(run.run_id)
      setFeedback({ tone: 'ok', text: '已打开产物目录' })
    } catch (cause) {
      setFeedback({ tone: 'danger', text: errorText(cause, '打开产物目录失败') })
    } finally {
      setBusy(null)
    }
  }

  const handleRunAction = async (action: RunActionSpec) => {
    setBusy(`action-${action.id}`)
    setFeedback(null)
    try {
      const nextRun = await runAction(run.run_id, action.id)
      await refreshQueries(run.run_id)
      void queryClient.invalidateQueries({ queryKey: ['run', nextRun.run_id] })
      setFeedback({ tone: 'ok', text: `已启动「${action.label}」任务 (${nextRun.run_id})` })
      onActionRun?.(nextRun)
    } catch (cause) {
      setFeedback({ tone: 'danger', text: errorText(cause, `${action.label}启动失败`) })
    } finally {
      setBusy(null)
    }
  }

  const handleArtifact = async (artifact: Artifact, action: 'open' | 'reveal') => {
    const id = artifactId(artifact)
    const actionKey: BusyAction = `artifact-${id}-${action}`
    setBusy(actionKey)
    setFeedback(null)
    try {
      await openArtifact(action, id)
      setFeedback({
        tone: 'ok',
        text: `${action === 'open' ? '已打开' : '已在文件夹中定位'} ${artifactTitle(artifact)}`,
      })
    } catch (cause) {
      setFeedback({
        tone: 'danger',
        text: errorText(cause, action === 'open' ? '打开产物失败' : '定位产物失败'),
      })
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className={className}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <RunStatusBadge status={run.status} />
        <span className="mono text-2xs text-ink-3">{run.run_id}</span>
        <span className="text-2xs text-ink-3">耗时 {fmtDur(run.elapsed_sec)}</span>
        <div className="ml-auto flex items-center gap-2">
          {actions.map((action) => (
            <Button
              key={action.id}
              type="button"
              size="sm"
              disabled={busy !== null}
              title={action.hint || action.label}
              onClick={() => void handleRunAction(action)}
            >
              {busy === `action-${action.id}` ? (
                <LoaderCircle className="animate-spin" />
              ) : null}
              {busy === `action-${action.id}` ? `${action.label}中…` : action.label}
            </Button>
          ))}
          {active && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={busy !== null}
              onClick={() => void handleCancel()}
              className="text-danger hover:border-danger/40 hover:text-danger"
            >
              {busy === 'cancel' ? <LoaderCircle className="animate-spin" /> : <Square />}
              取消任务
            </Button>
          )}
          {(artifacts.length > 0 || run.output_dir) && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={busy !== null}
              onClick={() => void handleOpenOutput()}
            >
              {busy === 'output' ? <LoaderCircle className="animate-spin" /> : <FolderOpen />}
              打开产物目录
            </Button>
          )}
        </div>
      </div>

      <div className="mt-4">
        <div className="mb-1.5 flex items-center justify-between gap-3 text-xs">
          <span className="font-medium text-ink-2">
            {label || (active ? '正在处理' : '处理进度')}
          </span>
          <span className="mono text-2xs text-ink-3">
            {percent === null ? (indeterminate ? '处理中' : '—') : `${Math.round(percent)}%`}
          </span>
        </div>
        <div
          role="progressbar"
          aria-label="处理进度"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={percent === null ? undefined : Math.round(percent)}
          aria-valuetext={
            percent === null ? (indeterminate ? '处理中' : '暂无进度') : `${Math.round(percent)}%`
          }
          className="h-2 overflow-hidden rounded-full bg-black/[0.06]"
        >
          <div
            className={`h-full rounded-full bg-brand transition-[width] duration-300 ${
              indeterminate ? 'animate-pulse' : ''
            }`}
            style={{ width: `${percent ?? (indeterminate ? 38 : 0)}%` }}
          />
        </div>
      </div>

      {error && (
        <div className="mt-4 rounded-xl border border-danger/25 bg-danger-soft px-3 py-2.5 text-sm text-danger">
          <div className="flex items-start gap-2">
            <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            <div className="min-w-0 flex-1">
              <div className="font-medium">{error}</div>
              {errorDetail && (
                <details className="mt-1 text-xs">
                  <summary className="cursor-pointer select-none">错误详情</summary>
                  <pre className="mono mt-1 max-h-48 overflow-auto whitespace-pre-wrap break-words">
                    {errorDetail}
                  </pre>
                </details>
              )}
            </div>
          </div>
        </div>
      )}

      {feedback && (
        <p
          role={feedback.tone === 'danger' ? 'alert' : 'status'}
          className={`mt-3 text-xs ${feedback.tone === 'danger' ? 'text-danger' : 'text-ok'}`}
        >
          {feedback.text}
        </p>
      )}

      {stages.length > 0 && (
        <ol className="mt-4 grid gap-1.5 sm:grid-cols-2">
          {stages.map((stage) => {
            const done = stage.status === 'succeeded' || stage.status === 'done'
            const failed = stage.status === 'failed'
            const running = stage.status === 'running'
            return (
              <li
                key={stage.id}
                className="flex items-start gap-2 rounded-lg border border-hairline bg-canvas/60 px-2.5 py-2 text-xs"
              >
                {done ? (
                  <CircleCheck className="mt-0.5 size-3.5 shrink-0 text-ok" aria-hidden="true" />
                ) : failed ? (
                  <CircleAlert
                    className="mt-0.5 size-3.5 shrink-0 text-danger"
                    aria-hidden="true"
                  />
                ) : (
                  <span
                    className={`mt-1 size-2 shrink-0 rounded-full ${
                      running ? 'animate-pulse bg-brand' : 'bg-line'
                    }`}
                    aria-hidden="true"
                  />
                )}
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate font-medium text-ink-2">
                      {stage.label || stage.id}
                    </span>
                    <span className="shrink-0 text-2xs text-ink-3">
                      {stageStatusLabel(stage.status)}
                      {typeof stage.percent_in_stage === 'number'
                        ? ` ${Math.round(stage.percent_in_stage)}%`
                        : ''}
                    </span>
                  </div>
                  {stage.detail && <p className="mt-0.5 text-2xs text-ink-3">{stage.detail}</p>}
                </div>
              </li>
            )
          })}
        </ol>
      )}

      <section className="mt-4" aria-label="运行日志">
        <div className="mb-1.5 flex items-center justify-between">
          <h3 className="text-xs font-medium text-ink-2">日志</h3>
          <span className="text-2xs text-ink-3">{logs.length} 条</span>
        </div>
        <div className="max-h-72 overflow-auto rounded-xl border border-hairline bg-[#0f1720] p-3 text-[11px] leading-relaxed text-slate-200">
          {logs.length === 0 ? (
            <p className="text-slate-400">暂无日志</p>
          ) : (
            logs.map((log, index) => (
              <div key={`${log.seq ?? 'log'}-${index}`} className="flex gap-2 font-mono">
                <span className="shrink-0 text-slate-500">
                  {log.ts?.slice(11, 19) || String(index + 1).padStart(2, '0')}
                </span>
                <span
                  className={`min-w-0 flex-1 whitespace-pre-wrap break-words ${logLevelClass(log.level)}`}
                >
                  {log.text}
                </span>
              </div>
            ))
          )}
          <div ref={logEndRef} />
        </div>
      </section>

      {artifacts.length > 0 && (
        <section className="mt-4" aria-label="产物列表">
          <div className="mb-1.5 flex items-center justify-between">
            <h3 className="text-xs font-medium text-ink-2">产物</h3>
            <span className="text-2xs text-ink-3">{artifacts.length} 个</span>
          </div>
          <ul className="space-y-2">
            {artifacts.map((artifact, index) => {
              const id = artifactId(artifact)
              const sheets = artifactSheets(artifact)
              return (
                <li
                  key={id || `${artifact.filename}-${index}`}
                  className="rounded-xl border border-hairline bg-white px-3 py-2.5"
                >
                  <div className="flex flex-wrap items-start gap-2">
                    <div className="min-w-0 flex-1">
                      <div
                        className="truncate text-sm font-medium text-ink"
                        title={artifactTitle(artifact)}
                      >
                        {artifactTitle(artifact)}
                      </div>
                      <div className="mt-0.5 flex flex-wrap gap-x-2 text-2xs text-ink-3">
                        <span>{artifactKindLabel(artifact.kind)}</span>
                        <span>{fmtBytes(artifact.size_bytes)}</span>
                        {artifact.complete === false && <span className="text-warn">正在生成</span>}
                      </div>
                      {artifact.description && (
                        <p className="mt-1 text-xs text-ink-2">{artifact.description}</p>
                      )}
                      {sheets.length > 0 && (
                        <p className="mt-1 text-2xs text-ink-3">工作表：{sheets.join(' / ')}</p>
                      )}
                    </div>
                    <div className="flex items-center gap-1.5">
                      <Button
                        type="button"
                        size="xs"
                        disabled={!id || busy !== null}
                        onClick={() => void handleArtifact(artifact, 'open')}
                      >
                        {busy === `artifact-${id}-open` ? (
                          <LoaderCircle className="animate-spin" />
                        ) : (
                          <Eye />
                        )}
                        打开
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        size="xs"
                        disabled={!id || busy !== null}
                        onClick={() => void handleArtifact(artifact, 'reveal')}
                      >
                        {busy === `artifact-${id}-reveal` ? (
                          <LoaderCircle className="animate-spin" />
                        ) : (
                          <FolderOpen />
                        )}
                        定位
                      </Button>
                    </div>
                  </div>
                </li>
              )
            })}
          </ul>
        </section>
      )}

      {(run.output_dir || warnings.length > 0 || run.summary !== undefined) && (
        <details className="mt-4 rounded-xl border border-hairline bg-canvas/60 px-3 py-2 text-xs text-ink-2">
          <summary className="cursor-pointer select-none font-medium">运行详情</summary>
          {run.output_dir && (
            <div className="mt-2 flex min-w-0 gap-2 text-2xs">
              <span className="shrink-0 text-ink-3">输出目录</span>
              <span className="mono min-w-0 break-all text-ink-2">{run.output_dir}</span>
            </div>
          )}
          {warnings.length > 0 && (
            <div className="mt-2">
              <div className="text-2xs font-medium text-warn">警告（{warnings.length}）</div>
              <ul className="mt-1 list-disc space-y-1 pl-4 text-2xs text-ink-2">
                {warnings.map((warning, index) => (
                  <li key={index} className="break-words">
                    {formatUnknown(warning)}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {run.summary !== undefined && run.summary !== null && (
            <pre className="mono mt-2 max-h-48 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-white p-2 text-2xs text-ink-2">
              {formatUnknown(run.summary)}
            </pre>
          )}
        </details>
      )}
    </div>
  )
}
