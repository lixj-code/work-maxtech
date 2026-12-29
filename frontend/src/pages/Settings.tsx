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
import { HintBadge } from '@/components/HintBadge'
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
  const [draftRoot, setDraftRoot] = useState<string | null>(null)
  const effectiveDraft = draftRoot ?? savedRoot
  const dirty = draftRoot !== null && draftRoot.trim() !== savedRoot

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
    if (wsSwitching) return
    if (!root) {
      setWsFeedback({ tone: 'danger', text: '请输入工作目录路径' })
      return
    }
    if (root === savedRoot) return
    setWsSwitching(true)
    setWsFeedback(null)
    try {
      const next = await setWorkspace(root)
      queryClient.setQueryData(['workspace'], next)
      await queryClient.invalidateQueries({ queryKey: ['config'] })
      setDraftRoot(next.root)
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
            <h1 className="text-[26px] leading-tight font-semibold tracking-[-0.02em] text-ink">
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
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-danger/25 bg-danger-soft px-3 py-2.5 text-sm text-danger">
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
                <span className="flex size-8 items-center justify-center rounded-[10px] bg-brand-soft text-brand">
                  <HardDrive className="size-4" />
                </span>
                <div className="flex items-center gap-1.5">
                  <h2 className="text-base font-semibold">工作目录</h2>
                  <HintBadge
                    label="工作目录说明"
                    content="输入表、输出产物都基于这个根目录。修改路径或点选最近使用后，需点击「切换」或按 Enter 才会生效。"
                  />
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
                  {dirty && (
                    <span className="rounded-full bg-warn-soft px-2 py-0.5 text-2xs font-medium text-warn">
                      未保存 · 待切换
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  <Input
                    id="workspace-root"
                    value={effectiveDraft}
                    onChange={(event) => {
                      setDraftRoot(event.target.value)
                      setWsFeedback(null)
                    }}
                    placeholder="输入本机工作目录路径"
                    disabled={wsSwitching}
                    title={effectiveDraft || undefined}
                    onKeyDown={(event) => {
                      if (event.key !== 'Enter') return
                      event.preventDefault()
                      void handleSwitchWorkspace(effectiveDraft)
                    }}
                    className="bg-white font-mono text-xs"
                  />
                  <Button
                    type="button"
                    variant="outline"
                    size="icon"
                    title="浏览选择文件夹（仅填入路径）"
                    aria-label="浏览选择文件夹"
                    disabled={wsSwitching}
                    onClick={() => setBrowserOpen(true)}
                    className="size-9"
                  >
                    <FolderOpen />
                  </Button>
                  <Button
                    type="button"
                    disabled={wsSwitching || !dirty || !effectiveDraft.trim()}
                    onClick={() => void handleSwitchWorkspace(effectiveDraft)}
                    className="h-9 shrink-0 bg-brand px-4 text-sm text-white hover:bg-brand/90"
                  >
                    {wsSwitching && <LoaderCircle className="animate-spin" />}
                    {wsSwitching ? '切换中' : '切换'}
                  </Button>
                </div>
                <p className="mt-2 break-all text-2xs text-ink-3">
                  当前已生效：<span className="font-mono">{savedRoot || '未设置'}</span>
                </p>
              </div>

              {recentRoots.length > 0 && (
                <div>
                  <div className="mb-1.5 flex items-center gap-1.5 text-2xs font-medium text-ink-3">
                    <span>最近使用</span>
                    <HintBadge
                      label="最近使用说明"
                      content="点击条目仅填入输入框，不会立即切换；确认后点击「切换」或按 Enter 生效。"
                    />
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {recentRoots.map((root) => {
                      const isCurrent = root === savedRoot
                      const isDraft = !isCurrent && root === effectiveDraft.trim()
                      return (
                        <button
                          key={root}
                          type="button"
                          disabled={wsSwitching}
                          onClick={() => {
                            setDraftRoot(root)
                            setWsFeedback(null)
                          }}
                          className={
                            isCurrent
                              ? 'inline-flex max-w-full items-center gap-1.5 rounded-full border border-brand-line bg-brand-soft px-2.5 py-1 text-2xs text-brand disabled:opacity-50'
                              : isDraft
                                ? 'inline-flex max-w-full items-center gap-1.5 rounded-full border border-brand-line bg-white px-2.5 py-1 text-2xs text-brand ring-2 ring-brand/10 disabled:opacity-50'
                                : 'inline-flex max-w-full items-center gap-1.5 rounded-full border border-hairline bg-white px-2.5 py-1 text-2xs text-ink-2 hover:border-brand-line hover:text-brand disabled:opacity-50'
                          }
                          title={root}
                        >
                          <span className="truncate font-mono">{root}</span>
                          {isCurrent && (
                            <span className="shrink-0 rounded-full bg-white/80 px-1.5 py-0.5 text-2xs leading-none text-brand">
                              当前生效
                            </span>
                          )}
                        </button>
                      )
                    })}
                  </div>
                </div>
              )}

              <FeedbackLine feedback={wsFeedback} />
            </div>
          </section>
          <section className="surface-card p-4">
            <div className="flex items-center gap-2">
              <span className="flex size-8 items-center justify-center rounded-[10px] bg-brand-soft text-brand">
                <Gauge className="size-4" />
              </span>
              <div className="flex items-center gap-1.5">
                <h2 className="text-base font-semibold">并发数</h2>
                <HintBadge label="并发数说明" content="同时运行的任务数，范围 1–4" />
              </div>
            </div>
            <div className="mt-4 inline-flex rounded-lg border border-hairline bg-canvas p-0.5">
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
                        ? 'flex h-8 w-14 items-center justify-center rounded-lg border border-brand-line bg-white text-sm font-medium text-brand tabular-nums'
                        : 'flex h-8 w-14 items-center justify-center rounded-lg border border-transparent text-sm text-ink-2 hover:text-ink disabled:opacity-50 tabular-nums'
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
        initialPath={effectiveDraft.trim() || savedRoot}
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
