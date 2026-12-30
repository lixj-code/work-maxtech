import { useEffect, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { CircleAlert, Eye, FolderOpen, LoaderCircle, Square } from 'lucide-react'

import { artifactId, cancelRun, openArtifact, openRunOutput, runAction } from '@/api'
import type { Artifact, Run, RunActionSpec } from '@/api/types'
import { RunStatusBadge } from '@/components/RunStatusBadge'
import { Button } from '@/components/ui/button'
import { fmtBytes, fmtDur } from '@/lib/format'
import {
  isProgressIndeterminate,
  isRunActive,
  logLevelClass,
  progressLabel,
  progressPercent,
  runErrorDetail,
  runErrorText,
  stageStatusLabel,
} from '@/lib/run'

type BusyAction = 'cancel' | 'output' | `artifact-${string}-open` | `action-${string}`

interface Feedback {
  tone: 'ok' | 'danger'
  text: string
}

export interface RunPanelProps {
  run: Run
  className?: string
  /** 是否在头部 meta 行显示 run_id / 耗时（/runs 页把它们放在「任务详情」行时传 false） */
  showHeaderMeta?: boolean
  /** run_actions 触发新任务后的回调(页面用来把当前 run_id 切到新任务流) */
  onActionRun?: (run: Run) => void
}

function errorText(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback
}

function artifactTitle(artifact: Artifact): string {
  return artifact.filename || artifact.path || artifactId(artifact) || '未命名产物'
}

export function RunPanel({ run, className, showHeaderMeta = true, onActionRun }: RunPanelProps) {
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

  const handleArtifact = async (artifact: Artifact) => {
    const id = artifactId(artifact)
    setBusy(`artifact-${id}-open`)
    setFeedback(null)
    try {
      await openArtifact('open', id)
      setFeedback({ tone: 'ok', text: `已打开 ${artifactTitle(artifact)}` })
    } catch (cause) {
      setFeedback({ tone: 'danger', text: errorText(cause, '打开产物失败') })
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

  return (
    <div className={className}>
      {(showHeaderMeta || actions.length > 0 || active) && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          {showHeaderMeta && (
            <>
              <RunStatusBadge status={run.status} />
              <span className="mono text-2xs text-ink-3">{run.run_id}</span>
              <span className="text-2xs text-ink-3">耗时 {fmtDur(run.elapsed_sec)}</span>
            </>
          )}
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
                {busy === `action-${action.id}` ? <LoaderCircle className="animate-spin" /> : null}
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
          </div>
        </div>
      )}

      <div className="mt-4">
        <div className="mb-2 flex items-center justify-between gap-3">
          <span className="text-xs font-medium text-ink-2">
            {label || (active ? '正在处理' : '处理进度')}
          </span>
          <span className="mono text-2xs text-ink-3 tabular-nums">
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
          className="h-1.5 overflow-hidden rounded-full bg-black/[0.06]"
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
        <ol
          className="mt-4 divide-y divide-hairline overflow-hidden rounded-xl border border-hairline bg-canvas/40"
          aria-label="处理步骤"
        >
          {stages.map((stage) => {
            const done = stage.status === 'succeeded' || stage.status === 'done'
            const failed = stage.status === 'failed'
            const running = stage.status === 'running'
            const tone = done
              ? 'text-ok'
              : failed
                ? 'text-danger'
                : running
                  ? 'text-brand'
                  : 'text-ink-3'
            return (
              <li
                key={stage.id}
                className="flex items-center justify-between gap-3 px-3 py-2 text-xs leading-4"
              >
                <span className="flex min-w-0 items-center gap-2">
                  <span
                    className={`size-1.5 shrink-0 rounded-full ${
                      done || failed || running ? 'bg-current' : 'bg-line'
                    } ${tone} ${running ? 'animate-pulse' : ''}`}
                    aria-hidden="true"
                  />
                  <span className="truncate text-ink-2">{stage.label || stage.id}</span>
                </span>
                <span className={`shrink-0 text-2xs ${tone}`}>
                  {stageStatusLabel(stage.status)}
                </span>
              </li>
            )
          })}
        </ol>
      )}

      {(artifacts.length > 0 || run.output_dir) && (
        <section className="mt-5" aria-label="产物">
          <div className="mb-2 flex flex-wrap items-center gap-2">
            <h3 className="text-xs font-medium text-ink-2">产物</h3>
            <Button
              type="button"
              variant="outline"
              size="xs"
              disabled={busy !== null}
              onClick={() => void handleOpenOutput()}
            >
              {busy === 'output' ? <LoaderCircle className="animate-spin" /> : <FolderOpen />}
              打开产物目录
            </Button>
          </div>
          {artifacts.length > 0 ? (
            <div className="overflow-x-auto rounded-xl border border-hairline bg-white">
              <table className="w-full table-fixed border-collapse text-left text-xs">
                <colgroup>
                  <col />
                  <col className="w-28" />
                  <col className="w-24" />
                </colgroup>
                <thead className="bg-canvas/60 text-2xs text-ink-3">
                  <tr className="border-b border-hairline">
                    <th scope="col" className="px-3 py-2 font-medium">
                      表名
                    </th>
                    <th scope="col" className="px-3 py-2 text-right font-medium">
                      大小
                    </th>
                    <th scope="col" className="px-3 py-2 text-right font-medium">
                      打开
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-hairline">
                  {artifacts.map((artifact, index) => {
                    const id = artifactId(artifact)
                    const title = artifactTitle(artifact)
                    return (
                      <tr
                        key={id || `${artifact.filename}-${index}`}
                        className="hover:bg-canvas/50"
                      >
                        <td className="px-3 py-2.5">
                          <span
                            className="mono block truncate text-ink-2"
                            title={artifact.path || title}
                          >
                            {title}
                          </span>
                        </td>
                        <td className="mono px-3 py-2.5 text-right whitespace-nowrap text-2xs text-ink-3 tabular-nums">
                          {fmtBytes(artifact.size_bytes)}
                          {artifact.complete === false && (
                            <span className="ml-1 text-warn">生成中</span>
                          )}
                        </td>
                        <td className="px-3 py-2.5 text-right whitespace-nowrap">
                          <Button
                            type="button"
                            variant="outline"
                            size="xs"
                            disabled={!id || busy !== null}
                            onClick={() => void handleArtifact(artifact)}
                          >
                            {busy === `artifact-${id}-open` ? (
                              <LoaderCircle className="animate-spin" />
                            ) : (
                              <Eye />
                            )}
                            打开
                          </Button>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-2xs text-ink-3">暂无产物</p>
          )}
        </section>
      )}

      <section className="mt-5" aria-label="运行日志">
        <div className="mb-2 flex items-center justify-between">
          <h3 className="text-xs font-medium text-ink-2">日志</h3>
          <span className="text-2xs text-ink-3 tabular-nums">{logs.length} 条</span>
        </div>
        <div className="max-h-72 overflow-auto rounded-xl border border-hairline bg-[#1d1d1f] p-3 font-mono text-xs leading-5 text-white/90">
          {logs.length === 0 ? (
            <p className="text-slate-400">暂无日志</p>
          ) : (
            logs.map((log, index) => (
              <div key={`${log.seq ?? 'log'}-${index}`} className="flex gap-2">
                <span className="shrink-0 text-slate-500 tabular-nums select-none">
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
    </div>
  )
}
