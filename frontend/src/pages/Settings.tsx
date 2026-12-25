import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import {
  CircleAlert,
  CircleCheck,
  Folder,
  FolderOpen,
  Gauge,
  HardDrive,
  LoaderCircle,
  Power,
  RefreshCw,
  Save,
  Sparkles,
} from 'lucide-react'

import { openWorkspace, patchConfig, setWorkspace, shutdownService, tidyWorkspace } from '@/api'
import type { AppConfig, TidyResponse } from '@/api/types'
import { resolveWorkspaceRoot } from '@/api/types'
import { FsBrowserDialog } from '@/components/FsBrowserDialog'
import { MockBadge } from '@/components/MockBadge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useConfig, useWorkspace } from '@/hooks/queries'
import { fmtBytes } from '@/lib/format'
import { formatUnknown } from '@/lib/run'

type Feedback = {
  tone: 'ok' | 'danger'
  text: string
}

type WorkspaceAction = 'save' | 'open' | 'tidy'

const CONCURRENCY_OPTIONS = [1, 2, 3, 4]

function errorText(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback
}

function limitBytes(value: number | null | undefined): string {
  if (value === undefined) return '—'
  if (value === null) return '不限'
  return fmtBytes(value)
}

function limitCount(value: number | null | undefined, unit: string): string {
  if (value === undefined) return '—'
  if (value === null) return '不限'
  return `${value} ${unit}`
}

function uploadLimits(config: AppConfig | undefined) {
  const limits = config?.upload_limits
  return {
    maxFile:
      limits?.max_file_bytes !== undefined ? limits.max_file_bytes : config?.upload_max_file_bytes,
    maxBatch:
      limits?.max_batch_bytes !== undefined
        ? limits.max_batch_bytes
        : config?.upload_max_batch_bytes,
    maxFiles: limits?.max_files,
    expire: limits?.expire_hours !== undefined ? limits.expire_hours : config?.upload_expire_hours,
  }
}

function FeedbackLine({ feedback }: { feedback: Feedback | null }) {
  if (!feedback) return null
  return (
    <p
      role={feedback.tone === 'danger' ? 'alert' : 'status'}
      className={
        feedback.tone === 'danger'
          ? 'mt-3 flex items-start gap-1.5 text-xs text-danger'
          : 'mt-3 flex items-start gap-1.5 text-xs text-ok'
      }
    >
      {feedback.tone === 'danger' ? (
        <CircleAlert className="mt-0.5 size-3.5 shrink-0" />
      ) : (
        <CircleCheck className="mt-0.5 size-3.5 shrink-0" />
      )}
      <span>{feedback.text}</span>
    </p>
  )
}

export default function Settings() {
  const queryClient = useQueryClient()
  const configQuery = useConfig()
  const workspaceQuery = useWorkspace()
  const config = configQuery.data
  const workspace = workspaceQuery.data

  const savedRoot = workspace?.root ?? (config ? resolveWorkspaceRoot(config) : '')
  const [draftRoot, setDraftRoot] = useState<string | null>(null)
  const effectiveRoot = draftRoot ?? savedRoot

  const [browserOpen, setBrowserOpen] = useState(false)
  const [wsBusy, setWsBusy] = useState<WorkspaceAction | null>(null)
  const [wsFeedback, setWsFeedback] = useState<Feedback | null>(null)
  const [tidyResult, setTidyResult] = useState<TidyResponse | null>(null)

  const [concurrencyBusy, setConcurrencyBusy] = useState<number | null>(null)
  const [concurrencyFeedback, setConcurrencyFeedback] = useState<Feedback | null>(null)

  const [confirmShutdown, setConfirmShutdown] = useState(false)
  const [shutdownBusy, setShutdownBusy] = useState(false)
  const [shutdownDone, setShutdownDone] = useState(false)
  const [shutdownFeedback, setShutdownFeedback] = useState<Feedback | null>(null)

  const loading = configQuery.isPending && workspaceQuery.isPending
  const loadError = workspaceQuery.error ?? configQuery.error
  const dirs = workspace?.input_dirs ?? workspace?.dirs ?? []
  const recentRoots = workspace?.recent_roots ?? []
  const limits = uploadLimits(config)
  const currentConcurrency = config?.max_concurrent ?? 1
  const dirty = draftRoot !== null && draftRoot.trim() !== savedRoot

  const refresh = () => {
    void workspaceQuery.refetch()
    void configQuery.refetch()
  }

  const handleSaveWorkspace = async () => {
    const root = effectiveRoot.trim()
    if (!root) {
      setWsFeedback({ tone: 'danger', text: '请输入工作目录路径' })
      return
    }
    setWsBusy('save')
    setWsFeedback(null)
    try {
      const next = await setWorkspace(root)
      queryClient.setQueryData(['workspace'], next)
      await queryClient.invalidateQueries({ queryKey: ['config'] })
      setDraftRoot(null)
      setTidyResult(null)
      setWsFeedback({ tone: 'ok', text: `工作目录已切换到 ${next.root}` })
    } catch (cause) {
      setWsFeedback({ tone: 'danger', text: errorText(cause, '切换工作目录失败') })
    } finally {
      setWsBusy(null)
    }
  }

  const handleOpenWorkspace = async () => {
    const path = effectiveRoot.trim() || savedRoot
    if (!path) {
      setWsFeedback({ tone: 'danger', text: '当前没有可打开的工作目录' })
      return
    }
    setWsBusy('open')
    setWsFeedback(null)
    try {
      await openWorkspace(path)
      setWsFeedback({ tone: 'ok', text: '已在文件管理器中打开工作目录' })
    } catch (cause) {
      setWsFeedback({ tone: 'danger', text: errorText(cause, '打开工作目录失败') })
    } finally {
      setWsBusy(null)
    }
  }

  const handleTidy = async () => {
    setWsBusy('tidy')
    setWsFeedback(null)
    try {
      const result = await tidyWorkspace()
      setTidyResult(result)
      await queryClient.invalidateQueries({ queryKey: ['workspace'] })
      setWsFeedback({
        tone: 'ok',
        text: `已归位 ${result.moved.length} 个散表，跳过 ${result.skipped.length} 个`,
      })
    } catch (cause) {
      setWsFeedback({ tone: 'danger', text: errorText(cause, '归位散表失败') })
    } finally {
      setWsBusy(null)
    }
  }

  const handleConcurrency = async (next: number) => {
    if (next === currentConcurrency) return
    setConcurrencyBusy(next)
    setConcurrencyFeedback(null)
    try {
      const updated = await patchConfig({ concurrency: next })
      queryClient.setQueryData(['config'], updated)
      setConcurrencyFeedback({ tone: 'ok', text: `并发数已设为 ${next}` })
    } catch (cause) {
      setConcurrencyFeedback({
        tone: 'danger',
        text: errorText(cause, '修改并发数失败'),
      })
    } finally {
      setConcurrencyBusy(null)
    }
  }

  const handleShutdown = async () => {
    setShutdownBusy(true)
    setShutdownFeedback(null)
    try {
      await shutdownService()
      setShutdownDone(true)
      setConfirmShutdown(false)
      setShutdownFeedback({
        tone: 'ok',
        text: '服务已关闭，请手动重新打开',
      })
    } catch (cause) {
      setShutdownFeedback({
        tone: 'danger',
        text: errorText(cause, '重启服务失败'),
      })
    } finally {
      setShutdownBusy(false)
    }
  }

  return (
    <div>
      <section className="mb-5 flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-[28px] leading-tight font-semibold tracking-[-0.02em] text-ink">
              设置
            </h1>
            <MockBadge />
          </div>
          <p className="mt-1.5 text-sm text-ink-3">工作目录、并发上限与上传限制。</p>
        </div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={workspaceQuery.isFetching || configQuery.isFetching}
          onClick={refresh}
        >
          {workspaceQuery.isFetching || configQuery.isFetching ? (
            <LoaderCircle className="animate-spin" />
          ) : (
            <RefreshCw />
          )}
          刷新
        </Button>
      </section>

      {loadError && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-danger/25 bg-danger-soft/50 px-3 py-2 text-sm text-danger">
          <span className="flex items-center gap-2">
            <CircleAlert className="size-4 shrink-0" />
            {errorText(loadError, '设置读取失败')}
          </span>
          <Button type="button" variant="outline" size="xs" onClick={refresh}>
            <RefreshCw />
            重试
          </Button>
        </div>
      )}

      {loading ? (
        <div className="surface-card flex items-center justify-center gap-2 px-6 py-14 text-sm text-ink-3">
          <LoaderCircle className="size-4 animate-spin" />
          正在读取设置…
        </div>
      ) : (
        <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1.25fr)_minmax(300px,0.75fr)]">
          <div className="min-w-0 space-y-5">
            <section className="surface-card overflow-hidden">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-hairline px-4 py-3">
                <div className="flex items-center gap-2">
                  <span className="flex size-8 items-center justify-center rounded-xl bg-brand-soft text-brand">
                    <HardDrive className="size-4" />
                  </span>
                  <div>
                    <h2 className="text-base font-semibold">工作目录</h2>
                    <p className="text-2xs text-ink-3">输入表、输出产物都基于这个根目录</p>
                  </div>
                </div>
                {workspace?.exists !== undefined && (
                  <span
                    className={
                      workspace.exists
                        ? 'inline-flex items-center gap-1 rounded-full bg-ok-soft px-2 py-0.5 text-2xs text-ok'
                        : 'inline-flex items-center gap-1 rounded-full bg-danger-soft px-2 py-0.5 text-2xs text-danger'
                    }
                  >
                    {workspace.exists ? '目录正常' : '目录不存在'}
                  </span>
                )}
              </div>

              <div className="space-y-4 p-4">
                <div>
                  <div className="mono truncate rounded-xl bg-canvas px-3 py-2 text-xs text-ink-2">
                    {savedRoot || '—'}
                  </div>
                </div>

                <div className="space-y-2">
                  <label htmlFor="workspace-root" className="block text-xs font-medium text-ink-2">
                    切换目录
                  </label>
                  <div className="flex flex-wrap gap-2">
                    <Input
                      id="workspace-root"
                      value={effectiveRoot}
                      onChange={(event) => {
                        setDraftRoot(event.target.value)
                        setWsFeedback(null)
                      }}
                      placeholder="输入或浏览本机工作目录"
                      disabled={wsBusy !== null}
                      className="min-w-0 flex-1 bg-white font-mono text-xs"
                    />
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={wsBusy !== null}
                      onClick={() => setBrowserOpen(true)}
                    >
                      <FolderOpen />
                      浏览
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={wsBusy !== null}
                      onClick={() => void handleOpenWorkspace()}
                    >
                      {wsBusy === 'open' ? (
                        <LoaderCircle className="animate-spin" />
                      ) : (
                        <FolderOpen />
                      )}
                      打开
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      disabled={wsBusy !== null || !effectiveRoot.trim() || !dirty}
                      onClick={() => void handleSaveWorkspace()}
                    >
                      {wsBusy === 'save' ? <LoaderCircle className="animate-spin" /> : <Save />}
                      保存
                    </Button>
                  </div>
                </div>

                {recentRoots.length > 0 && (
                  <div>
                    <div className="mb-1.5 text-2xs font-medium text-ink-3">最近使用</div>
                    <div className="flex flex-wrap gap-1.5">
                      {recentRoots.map((root) => (
                        <button
                          key={root}
                          type="button"
                          onClick={() => {
                            setDraftRoot(root)
                            setWsFeedback(null)
                          }}
                          className={
                            root === effectiveRoot
                              ? 'max-w-full truncate rounded-full border border-brand-line bg-brand-soft px-2.5 py-1 text-2xs text-brand'
                              : 'max-w-full truncate rounded-full border border-hairline bg-white px-2.5 py-1 text-2xs text-ink-2 hover:border-brand-line hover:text-brand'
                          }
                          title={root}
                        >
                          {root}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                {(dirs.length > 0 || workspace?.outputs_dir) && (
                  <div className="grid gap-2 sm:grid-cols-2">
                    {dirs.map((dir) => (
                      <div
                        key={dir.folder}
                        className="flex items-center gap-2 rounded-xl border border-hairline bg-white px-3 py-2 text-xs"
                      >
                        <Folder
                          className={
                            dir.exists
                              ? 'size-3.5 shrink-0 text-brand'
                              : 'size-3.5 shrink-0 text-ink-3'
                          }
                        />
                        <span className="min-w-0 flex-1 truncate text-ink-2">{dir.folder}</span>
                        <span
                          className={
                            dir.exists ? 'shrink-0 text-2xs text-ok' : 'shrink-0 text-2xs text-warn'
                          }
                        >
                          {dir.exists ? '已就绪' : '待创建'}
                        </span>
                      </div>
                    ))}
                    {workspace?.outputs_dir && (
                      <div className="flex items-center gap-2 rounded-xl border border-hairline bg-white px-3 py-2 text-xs sm:col-span-2">
                        <FolderOpen className="size-3.5 shrink-0 text-brand" />
                        <span className="shrink-0 text-ink-3">输出目录</span>
                        <span className="mono min-w-0 flex-1 truncate text-ink-2">
                          {workspace.outputs_dir}
                        </span>
                      </div>
                    )}
                  </div>
                )}

                <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-hairline bg-canvas/60 px-3 py-2.5">
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5 text-xs font-medium text-ink-2">
                      <Sparkles className="size-3.5 text-brand" />
                      归位散表
                    </div>
                    <p className="mt-0.5 text-2xs text-ink-3">
                      把工作目录里未归档的输入表移回对应输入文件夹。
                    </p>
                  </div>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={wsBusy !== null}
                    onClick={() => void handleTidy()}
                  >
                    {wsBusy === 'tidy' ? <LoaderCircle className="animate-spin" /> : <Sparkles />}
                    归位散表
                  </Button>
                </div>

                <FeedbackLine feedback={wsFeedback} />

                {tidyResult && (
                  <details className="rounded-xl border border-hairline bg-white px-3 py-2 text-xs">
                    <summary className="cursor-pointer select-none font-medium text-ink-2">
                      归位明细（移入 {tidyResult.moved.length}，跳过 {tidyResult.skipped.length}）
                    </summary>
                    {tidyResult.moved.length > 0 && (
                      <div className="mt-2">
                        <div className="text-2xs font-medium text-ok">已移入</div>
                        <ul className="mt-1 space-y-1 text-2xs text-ink-2">
                          {tidyResult.moved.map((item, index) => (
                            <li key={index} className="break-all">
                              {formatUnknown(item)}
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                    {tidyResult.skipped.length > 0 && (
                      <div className="mt-2">
                        <div className="text-2xs font-medium text-warn">已跳过</div>
                        <ul className="mt-1 space-y-1 text-2xs text-ink-2">
                          {tidyResult.skipped.map((item, index) => (
                            <li key={index} className="break-all">
                              {formatUnknown(item)}
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </details>
                )}
              </div>
            </section>

            <section className="surface-card p-4">
              <div className="flex items-center gap-2">
                <span className="flex size-8 items-center justify-center rounded-xl bg-brand-soft text-brand">
                  <HardDrive className="size-4" />
                </span>
                <div>
                  <h2 className="text-base font-semibold">上传限额</h2>
                  <p className="text-2xs text-ink-3">来自当前服务配置，只读展示</p>
                </div>
              </div>
              <dl className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
                <div className="rounded-xl border border-hairline bg-canvas/50 px-3 py-2.5">
                  <dt className="text-2xs text-ink-3">单文件</dt>
                  <dd className="mt-1 text-sm font-semibold text-ink">
                    {limitBytes(limits.maxFile)}
                  </dd>
                </div>
                <div className="rounded-xl border border-hairline bg-canvas/50 px-3 py-2.5">
                  <dt className="text-2xs text-ink-3">单批总量</dt>
                  <dd className="mt-1 text-sm font-semibold text-ink">
                    {limitBytes(limits.maxBatch)}
                  </dd>
                </div>
                <div className="rounded-xl border border-hairline bg-canvas/50 px-3 py-2.5">
                  <dt className="text-2xs text-ink-3">文件数量</dt>
                  <dd className="mt-1 text-sm font-semibold text-ink">
                    {limitCount(limits.maxFiles, '个')}
                  </dd>
                </div>
                <div className="rounded-xl border border-hairline bg-canvas/50 px-3 py-2.5">
                  <dt className="text-2xs text-ink-3">保留时间</dt>
                  <dd className="mt-1 text-sm font-semibold text-ink">
                    {limitCount(limits.expire, '小时')}
                  </dd>
                </div>
              </dl>
            </section>
          </div>

          <div className="min-w-0 space-y-5">
            <section className="surface-card p-4">
              <div className="flex items-center gap-2">
                <span className="flex size-8 items-center justify-center rounded-xl bg-brand-soft text-brand">
                  <Gauge className="size-4" />
                </span>
                <div>
                  <h2 className="text-base font-semibold">并发数</h2>
                  <p className="text-2xs text-ink-3">同时运行的任务数，范围 1–4</p>
                </div>
              </div>
              <div className="mt-4 grid grid-cols-4 gap-2">
                {CONCURRENCY_OPTIONS.map((option) => {
                  const active = currentConcurrency === option
                  const busy = concurrencyBusy === option
                  return (
                    <button
                      key={option}
                      type="button"
                      disabled={concurrencyBusy !== null}
                      aria-pressed={active}
                      onClick={() => void handleConcurrency(option)}
                      className={
                        active
                          ? 'flex h-12 items-center justify-center rounded-xl border border-brand bg-brand text-base font-semibold text-white'
                          : 'flex h-12 items-center justify-center rounded-xl border border-hairline bg-white text-base font-semibold text-ink-2 hover:border-brand-line hover:text-brand disabled:opacity-50'
                      }
                    >
                      {busy ? <LoaderCircle className="size-4 animate-spin" /> : option}
                    </button>
                  )
                })}
              </div>
              <p className="mt-3 text-2xs text-ink-3">
                当前生效：{currentConcurrency} 个任务
                {config?.counts
                  ? `（运行中 ${config.counts.running ?? 0}，排队 ${config.counts.queued ?? 0}）`
                  : ''}
              </p>
              <FeedbackLine feedback={concurrencyFeedback} />
            </section>

            <section className="surface-card border-danger/20 p-4">
              <div className="flex items-center gap-2">
                <span className="flex size-8 items-center justify-center rounded-xl bg-danger-soft text-danger">
                  <Power className="size-4" />
                </span>
                <div>
                  <h2 className="text-base font-semibold">重启服务</h2>
                  <p className="text-2xs text-ink-3">关闭本机后端进程，需手动重新启动</p>
                </div>
              </div>
              <p className="mt-3 text-xs leading-5 text-ink-3">
                正在运行的任务会中断。关闭后本页面无法再操作，请从桌面入口或启动脚本重新打开服务。
              </p>
              <div className="mt-4">
                {!confirmShutdown ? (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={shutdownBusy || shutdownDone}
                    onClick={() => {
                      setConfirmShutdown(true)
                      setShutdownFeedback(null)
                    }}
                    className="text-danger hover:border-danger/40 hover:text-danger"
                  >
                    <Power />
                    重启服务
                  </Button>
                ) : (
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-xs text-danger">确认关闭服务？</span>
                    <Button
                      type="button"
                      variant="outline"
                      size="xs"
                      disabled={shutdownBusy}
                      onClick={() => setConfirmShutdown(false)}
                    >
                      取消
                    </Button>
                    <Button
                      type="button"
                      size="xs"
                      disabled={shutdownBusy}
                      onClick={() => void handleShutdown()}
                      className="bg-danger text-white hover:bg-danger/85"
                    >
                      {shutdownBusy ? <LoaderCircle className="animate-spin" /> : <Power />}
                      确认关闭
                    </Button>
                  </div>
                )}
              </div>
              <FeedbackLine feedback={shutdownFeedback} />
            </section>
          </div>
        </div>
      )}

      <FsBrowserDialog
        open={browserOpen}
        onOpenChange={setBrowserOpen}
        mode="directory"
        initialPath={effectiveRoot || savedRoot}
        onSelect={(paths) => {
          const next = paths[0]
          if (next) {
            setDraftRoot(next)
            setWsFeedback(null)
          }
        }}
      />
    </div>
  )
}
