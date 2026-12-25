import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import {
  CircleAlert,
  CircleCheck,
  FolderOpen,
  Gauge,
  HardDrive,
  LoaderCircle,
  RefreshCw,
} from 'lucide-react'

import { patchConfig, setWorkspace } from '@/api'
import { resolveWorkspaceRoot } from '@/api/types'
import { FsBrowserDialog } from '@/components/FsBrowserDialog'
import { MockBadge } from '@/components/MockBadge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useConfig, useWorkspace } from '@/hooks/queries'

type Feedback = {
  tone: 'ok' | 'danger'
  text: string
}

const CONCURRENCY_OPTIONS = [1, 2, 3, 4]

function errorText(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback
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

  const [browserOpen, setBrowserOpen] = useState(false)
  const [wsSwitching, setWsSwitching] = useState(false)
  const [wsFeedback, setWsFeedback] = useState<Feedback | null>(null)

  const [concurrencyBusy, setConcurrencyBusy] = useState<number | null>(null)
  const [concurrencyFeedback, setConcurrencyFeedback] = useState<Feedback | null>(null)

  const loading = configQuery.isPending && workspaceQuery.isPending
  const loadError = workspaceQuery.error ?? configQuery.error
  const recentRoots = workspace?.recent_roots ?? []
  const currentConcurrency = config?.max_concurrent ?? 1

  const refresh = () => {
    void workspaceQuery.refetch()
    void configQuery.refetch()
  }

  const handleSwitchWorkspace = async (path: string) => {
    const root = path.trim()
    if (!root || root === savedRoot || wsSwitching) return
    setWsSwitching(true)
    setWsFeedback(null)
    try {
      const next = await setWorkspace(root)
      queryClient.setQueryData(['workspace'], next)
      await queryClient.invalidateQueries({ queryKey: ['config'] })
      setWsFeedback({ tone: 'ok', text: `工作目录已切换到 ${next.root}` })
    } catch (cause) {
      setWsFeedback({ tone: 'danger', text: errorText(cause, '切换工作目录失败') })
    } finally {
      setWsSwitching(false)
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
          <p className="mt-1.5 text-sm text-ink-3">工作目录与并发上限。</p>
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
        <div className="grid items-start gap-5 md:grid-cols-2">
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
              <div className="rounded-xl border border-hairline bg-canvas/40 p-3">
                <div className="mb-2 flex items-center justify-between gap-2">
                  <label htmlFor="workspace-root" className="block text-xs font-medium text-ink-2">
                    当前目录
                  </label>
                </div>
                <div className="relative">
                  <Input
                    id="workspace-root"
                    value={savedRoot}
                    readOnly
                    placeholder="点击选择本机工作目录"
                    disabled={wsSwitching}
                    aria-haspopup="dialog"
                    title={savedRoot || '点击选择工作目录'}
                    onClick={() => setBrowserOpen(true)}
                    onKeyDown={(event) => {
                      if (event.key !== 'Enter' && event.key !== ' ') return
                      event.preventDefault()
                      setBrowserOpen(true)
                    }}
                    className="cursor-pointer bg-white pr-8 font-mono text-xs"
                  />
                  {wsSwitching ? (
                    <LoaderCircle className="pointer-events-none absolute top-1/2 right-2.5 size-3.5 -translate-y-1/2 animate-spin text-ink-3" />
                  ) : (
                    <FolderOpen className="pointer-events-none absolute top-1/2 right-2.5 size-3.5 -translate-y-1/2 text-ink-3" />
                  )}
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
                        disabled={wsSwitching}
                        onClick={() => void handleSwitchWorkspace(root)}
                        className={
                          root === savedRoot
                            ? 'max-w-full truncate rounded-full border border-brand-line bg-brand-soft px-2.5 py-1 text-2xs text-brand'
                            : 'max-w-full truncate rounded-full border border-hairline bg-white px-2.5 py-1 text-2xs text-ink-2 hover:border-brand-line hover:text-brand disabled:opacity-50'
                        }
                        title={root}
                      >
                        {root}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              <FeedbackLine feedback={wsFeedback} />
            </div>
          </section>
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
        </div>
      )}

      <FsBrowserDialog
        open={browserOpen}
        onOpenChange={setBrowserOpen}
        mode="directory"
        initialPath={savedRoot}
        onSelect={(paths) => {
          const next = paths[0]
          if (next) void handleSwitchWorkspace(next)
        }}
      />
    </div>
  )
}
