import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { Link, useParams, useSearchParams } from 'react-router'
import {
  ArrowLeft,
  BookOpen,
  CircleAlert,
  CircleCheck,
  FileOutput,
  LoaderCircle,
  Play,
  RefreshCw,
  SearchX,
} from 'lucide-react'

import { preflight, startRun } from '@/api'
import type { AppSpec, Preflight, PreflightCheck, SlotSpec } from '@/api/types'
import { HintBadge } from '@/components/HintBadge'
import { MarkdownView } from '@/components/MarkdownView'
import { MockBadge } from '@/components/MockBadge'
import { RunPanel } from '@/components/RunPanel'
import { SlotField } from '@/components/SlotField'
import { Button } from '@/components/ui/button'
import { useApp, useDoc, useRunStream } from '@/hooks/queries'
import { fmtDur } from '@/lib/format'
import {
  buildInitialInputs,
  normalizeInputs,
  validateSlots,
  type SlotErrors,
  type SlotValues,
} from '@/lib/slots'

type DocTab = 'input' | 'output' | 'docs'
type BusyAction = 'preflight' | 'start' | null

const DOC_TABS: { id: DocTab; label: string }[] = [
  { id: 'input', label: '输入示例' },
  { id: 'output', label: '输出示例' },
  { id: 'docs', label: '文档' },
]

function messageOf(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback
}

function unknownText(value: unknown): string {
  if (typeof value === 'string') return value
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}

function checkFailed(check: PreflightCheck): boolean {
  return (
    check.ok === false ||
    ['failed', 'error', 'fail'].includes((check.status ?? '').toLowerCase()) ||
    ['error', 'failed', 'fail'].includes((check.level ?? '').toLowerCase())
  )
}

function AppPageSkeleton() {
  return (
    <div className="space-y-5" aria-label="正在加载应用信息">
      <div className="surface-card h-28 animate-pulse bg-white/60" />
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1.15fr)_minmax(280px,0.85fr)]">
        <div className="surface-card h-[420px] animate-pulse bg-white/60" />
        <div className="surface-card h-[320px] animate-pulse bg-white/60" />
      </div>
    </div>
  )
}

function AppUnavailable({
  id,
  message,
  onRetry,
}: {
  id: string | undefined
  message: string
  onRetry: () => void
}) {
  return (
    <div className="surface-card mx-auto max-w-xl p-8 text-center">
      <span className="mx-auto flex size-12 items-center justify-center rounded-2xl bg-warn-soft text-warn">
        <SearchX size={22} aria-hidden="true" />
      </span>
      <h1 className="mt-4 text-lg font-semibold">无法打开应用</h1>
      <p className="mt-2 text-sm text-ink-3">
        {id ? `应用「${id}」不存在，或后端暂不可用且不在内置 Mock 中。` : '缺少应用 ID。'}
      </p>
      <p className="mono mt-2 break-all text-2xs text-ink-3">{message}</p>
      <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
        <Button variant="outline" onClick={onRetry}>
          <RefreshCw />
          重试
        </Button>
        <Button asChild>
          <Link to="/">
            <ArrowLeft />
            返回应用总览
          </Link>
        </Button>
      </div>
    </div>
  )
}

function PreflightResult({ result }: { result: Preflight }) {
  const failed = result.checks.filter(checkFailed)
  return (
    <div
      className={
        result.ok
          ? 'rounded-xl border border-ok/25 bg-ok-soft/60 p-3'
          : 'rounded-xl border border-danger/25 bg-danger-soft/60 p-3'
      }
    >
      <div className="flex items-center gap-2 text-sm font-semibold">
        {result.ok ? (
          <CircleCheck className="size-4 text-ok" />
        ) : (
          <CircleAlert className="size-4 text-danger" />
        )}
        {result.ok ? '预检通过' : '预检未通过'}
      </div>
      {result.checks.length > 0 && (
        <ul className="mt-2 space-y-1.5">
          {result.checks.map((check, index) => (
            <li
              key={`${check.id ?? check.slot_id ?? index}`}
              className="flex items-start gap-2 text-xs leading-5 text-ink-2"
            >
              {checkFailed(check) ? (
                <CircleAlert className="mt-0.5 size-3.5 shrink-0 text-danger" />
              ) : (
                <CircleCheck className="mt-0.5 size-3.5 shrink-0 text-ok" />
              )}
              <span className="min-w-0">
                {check.label && <span className="font-medium">{check.label}：</span>}
                {check.message || (checkFailed(check) ? '检查未通过' : '正常')}
                {check.count !== undefined && (
                  <span className="ml-1 text-ink-3">（{check.count} 项）</span>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
      {failed.length === 0 && result.checks.length === 0 && (
        <p className="mt-1.5 text-xs text-ink-3">输入满足当前应用的运行条件。</p>
      )}
      {result.warnings.length > 0 && (
        <details className="mt-2 text-xs text-warn">
          <summary className="cursor-pointer">查看 {result.warnings.length} 条提示</summary>
          <pre className="mono mt-2 overflow-auto whitespace-pre-wrap text-2xs text-ink-2">
            {unknownText(result.warnings)}
          </pre>
        </details>
      )}
      {result.estimate !== undefined && (
        <p className="mt-2 text-xs text-ink-3">预计耗时：{unknownText(result.estimate)}</p>
      )}
    </div>
  )
}

function DocsPanel({ app }: { app: AppSpec }) {
  const [tab, setTab] = useState<DocTab>('input')
  const docQuery = useDoc(app.id)
  const guideUrl =
    app.docs.guide_url && /^https?:\/\//i.test(app.docs.guide_url) ? app.docs.guide_url : ''

  return (
    <section className="surface-card overflow-hidden">
      <div className="flex items-center justify-between gap-3 border-b border-hairline px-4 py-3">
        <div className="flex items-center gap-2">
          <BookOpen className="size-4 text-brand" />
          <h2 className="text-sm font-semibold">示例与文档</h2>
        </div>
        {guideUrl && (
          <a
            href={guideUrl}
            target="_blank"
            rel="noreferrer"
            className="text-xs text-brand hover:underline"
          >
            原文档
          </a>
        )}
      </div>
      <div role="tablist" aria-label="示例与文档" className="flex gap-1 px-3 pt-2">
        {DOC_TABS.map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={tab === item.id}
            onClick={() => setTab(item.id)}
            className={
              tab === item.id
                ? 'rounded-lg bg-brand-soft px-3 py-1.5 text-xs font-semibold text-brand'
                : 'rounded-lg px-3 py-1.5 text-xs text-ink-3 hover:bg-canvas hover:text-ink'
            }
          >
            {item.label}
          </button>
        ))}
      </div>
      <div className="p-4">
        {tab === 'input' &&
          (app.docs.input_example === undefined || app.docs.input_example === null ? (
            <p className="text-sm text-ink-3">暂无输入示例</p>
          ) : (
            <pre className="mono max-h-72 overflow-auto rounded-xl border border-hairline bg-canvas p-3 text-xs leading-5 whitespace-pre-wrap text-ink-2">
              {unknownText(app.docs.input_example)}
            </pre>
          ))}
        {tab === 'output' &&
          (app.docs.output_example === undefined || app.docs.output_example === null ? (
            <p className="text-sm text-ink-3">暂无输出示例</p>
          ) : (
            <pre className="mono max-h-72 overflow-auto rounded-xl border border-hairline bg-canvas p-3 text-xs leading-5 whitespace-pre-wrap text-ink-2">
              {unknownText(app.docs.output_example)}
            </pre>
          ))}
        {tab === 'docs' && (
          <>
            {docQuery.isLoading && (
              <div className="flex items-center gap-2 py-6 text-sm text-ink-3">
                <LoaderCircle className="size-4 animate-spin" />
                正在读取文档…
              </div>
            )}
            {docQuery.isError && (
              <div className="rounded-xl border border-danger/20 bg-danger-soft/50 p-3 text-sm text-danger">
                <p>{messageOf(docQuery.error, '文档加载失败')}</p>
                <Button
                  className="mt-3"
                  size="sm"
                  variant="outline"
                  onClick={() => void docQuery.refetch()}
                >
                  <RefreshCw />
                  重试
                </Button>
              </div>
            )}
            {!docQuery.isLoading &&
              !docQuery.isError &&
              (!docQuery.data || !docQuery.data.markdown.trim() ? (
                <p className="text-sm text-ink-3">暂无文档</p>
              ) : (
                <MarkdownView markdown={docQuery.data.markdown} />
              ))}
          </>
        )}
      </div>
    </section>
  )
}

function AppWorkspace({ app }: { app: AppSpec }) {
  const queryClient = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const [inputs, setInputs] = useState<SlotValues>(() => buildInitialInputs(app.slots))
  const [errors, setErrors] = useState<SlotErrors>({})
  const [preflightResult, setPreflightResult] = useState<Preflight | null>(null)
  const [busy, setBusy] = useState<BusyAction>(null)
  const [actionError, setActionError] = useState('')

  const runId = searchParams.get('run_id')
  const runQuery = useRunStream(runId)

  const updateSlot = (slot: SlotSpec, value: unknown) => {
    setInputs((current) => ({ ...current, [slot.id]: value }))
    setErrors((current) => {
      if (!current[slot.id]) return current
      const next = { ...current }
      delete next[slot.id]
      return next
    })
    setPreflightResult(null)
  }

  const validate = (): SlotValues | null => {
    const nextErrors = validateSlots(app.slots, inputs)
    setErrors(nextErrors)
    if (Object.keys(nextErrors).length > 0) {
      setPreflightResult(null)
      setActionError('请先补全或修正标出的输入项。')
      return null
    }
    return normalizeInputs(app.slots, inputs)
  }

  const runPreflight = async (normalized: SlotValues): Promise<Preflight | null> => {
    const result = await preflight(app.id, normalized)
    setPreflightResult(result)
    if (!result.ok) {
      const nextErrors: SlotErrors = {}
      for (const check of result.checks) {
        if (checkFailed(check) && check.slot_id) {
          nextErrors[check.slot_id] = check.message || '检查未通过'
        }
      }
      if (Object.keys(nextErrors).length > 0) setErrors(nextErrors)
      setActionError('预检未通过，请按提示修正后再开始处理。')
    }
    return result
  }

  const handlePreflight = async () => {
    setActionError('')
    const normalized = validate()
    if (!normalized) return
    setBusy('preflight')
    try {
      await runPreflight(normalized)
    } catch (error) {
      setPreflightResult(null)
      setActionError(messageOf(error, '预检失败，请稍后重试'))
    } finally {
      setBusy(null)
    }
  }

  const handleStart = async () => {
    setActionError('')
    const normalized = validate()
    if (!normalized) return
    setBusy('start')
    try {
      const result = await runPreflight(normalized)
      if (!result?.ok) return
      const run = await startRun(app.id, normalized)
      const next = new URLSearchParams(searchParams)
      next.set('run_id', run.run_id)
      setSearchParams(next, { replace: true })
      void queryClient.invalidateQueries({ queryKey: ['runs'] })
    } catch (error) {
      setActionError(messageOf(error, '任务启动失败，请稍后重试'))
    } finally {
      setBusy(null)
    }
  }

  const activeBusy = busy !== null

  return (
    <div className="space-y-5">
      <section className="surface-card flex flex-wrap items-start justify-between gap-4 p-5 sm:p-6">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <Link
              to="/"
              className="inline-flex items-center gap-1 text-xs text-ink-3 hover:text-brand"
            >
              <ArrowLeft className="size-3.5" />
              应用总览
            </Link>
            <span className="text-xs text-ink-3">/</span>
            <span className="rounded-full bg-canvas px-2 py-0.5 text-2xs text-ink-3">
              {app.category || '数据处理'}
            </span>
            <MockBadge />
          </div>
          <h1 className="mt-2 text-[26px] leading-tight font-semibold tracking-[-0.02em]">
            {app.name}
          </h1>
          <p className="mt-1 text-sm text-ink-3">{app.tagline}</p>
        </div>
        <div className="grid grid-cols-2 gap-2 text-center sm:flex">
          <div className="rounded-xl border border-hairline bg-canvas px-3 py-2">
            <div className="text-2xs text-ink-3">输入项</div>
            <div className="mt-0.5 text-sm font-semibold">{app.slots.length}</div>
          </div>
          <div className="rounded-xl border border-hairline bg-canvas px-3 py-2">
            <div className="text-2xs text-ink-3">产出项</div>
            <div className="mt-0.5 text-sm font-semibold">{app.outputs.length}</div>
          </div>
        </div>
      </section>

      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1.15fr)_minmax(280px,0.85fr)]">
        <div className="min-w-0 space-y-5">
          <section className="surface-card overflow-hidden">
            <div className="flex items-center justify-between gap-3 border-b border-hairline px-4 py-3">
              <div>
                <div className="text-2xs font-semibold tracking-[0.12em] text-ink-3 uppercase">
                  01 / 输入表
                </div>
                <h2 className="mt-0.5 text-base font-semibold">准备数据</h2>
              </div>
              <span className="rounded-full bg-canvas px-2.5 py-1 text-2xs text-ink-3">
                {app.slots.length} 个字段
              </span>
            </div>
            {app.slots.length > 0 ? (
              <div className="divide-y divide-hairline">
                {app.slots.map((slot) => (
                  <div key={`${app.id}:${slot.id}`} className="p-4">
                    <SlotField
                      appId={app.id}
                      slot={slot}
                      value={inputs[slot.id]}
                      error={errors[slot.id]}
                      onChange={(value) => updateSlot(slot, value)}
                      onError={(message) => {
                        setErrors((current) => {
                          const next = { ...current }
                          if (message) next[slot.id] = message
                          else delete next[slot.id]
                          return next
                        })
                        setPreflightResult(null)
                      }}
                    />
                  </div>
                ))}
              </div>
            ) : (
              <p className="p-5 text-sm text-ink-3">该应用没有输入项，可直接处理。</p>
            )}
          </section>

          <section className="surface-card p-4 sm:p-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="text-2xs font-semibold tracking-[0.12em] text-ink-3 uppercase">
                  02 / 操作
                </div>
                <div className="mt-0.5 flex items-center gap-1.5">
                  <h2 className="text-base font-semibold">预检并开始处理</h2>
                  <HintBadge
                    label="预检与处理说明"
                    content="开始处理会先执行预检；通过后立即创建任务，并在下方实时显示进度与日志。"
                  />
                </div>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button
                  variant="outline"
                  disabled={activeBusy}
                  onClick={() => void handlePreflight()}
                >
                  {busy === 'preflight' ? (
                    <LoaderCircle className="animate-spin" />
                  ) : (
                    <CircleCheck />
                  )}
                  仅预检
                </Button>
                <Button disabled={activeBusy} onClick={() => void handleStart()}>
                  {busy === 'start' ? <LoaderCircle className="animate-spin" /> : <Play />}
                  {busy === 'start' ? '正在启动…' : '开始处理'}
                </Button>
              </div>
            </div>
            {actionError && (
              <div
                role="alert"
                className="mt-3 flex items-start gap-2 rounded-xl border border-danger/20 bg-danger-soft/50 px-3 py-2 text-sm text-danger"
              >
                <CircleAlert className="mt-0.5 size-4 shrink-0" />
                <span>{actionError}</span>
              </div>
            )}
            {preflightResult && (
              <div className="mt-3">
                <PreflightResult result={preflightResult} />
              </div>
            )}
          </section>

          {runId && (
            <section className="surface-card p-4 sm:p-5">
              <div className="mb-3 flex items-center justify-between gap-3">
                <div>
                  <div className="text-2xs font-semibold tracking-[0.12em] text-ink-3 uppercase">
                    当前任务
                  </div>
                  <h2 className="mt-0.5 text-base font-semibold">处理进度</h2>
                </div>
                <button
                  type="button"
                  className="text-xs text-ink-3 hover:text-danger"
                  onClick={() => {
                    const next = new URLSearchParams(searchParams)
                    next.delete('run_id')
                    setSearchParams(next, { replace: true })
                  }}
                >
                  关闭此任务
                </button>
              </div>
              {runQuery.isLoading && (
                <div className="flex items-center gap-2 py-5 text-sm text-ink-3">
                  <LoaderCircle className="size-4 animate-spin" />
                  正在回查任务…
                </div>
              )}
              {runQuery.isError && (
                <div className="rounded-xl border border-danger/20 bg-danger-soft/50 p-3 text-sm text-danger">
                  {messageOf(runQuery.error, '任务加载失败')}
                  <Button
                    className="mt-2"
                    size="sm"
                    variant="outline"
                    onClick={() => void runQuery.refetch()}
                  >
                    <RefreshCw />
                    重试
                  </Button>
                </div>
              )}
              {runQuery.data && <RunPanel run={runQuery.data} />}
            </section>
          )}
        </div>

        <div className="min-w-0 space-y-5">
          <section className="surface-card overflow-hidden">
            <div className="flex items-center justify-between gap-3 border-b border-hairline px-4 py-3">
              <div>
                <div className="text-2xs font-semibold tracking-[0.12em] text-ink-3 uppercase">
                  03 / 产出表
                </div>
                <h2 className="mt-0.5 text-base font-semibold">会生成什么</h2>
              </div>
              <FileOutput className="size-4 text-brand" />
            </div>
            {app.outputs.length > 0 ? (
              <div className="divide-y divide-hairline">
                {app.outputs.map((output) => (
                  <div key={output.id} className="px-4 py-3">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <h3 className="text-sm font-medium">{output.label}</h3>
                        {output.description && (
                          <p className="mt-1 text-xs leading-5 text-ink-3">{output.description}</p>
                        )}
                      </div>
                      <span className="rounded-full bg-canvas px-2 py-0.5 text-2xs text-ink-3">
                        {output.kind || 'result'}
                      </span>
                    </div>
                    {output.filename_pattern && (
                      <code className="mono mt-2 block truncate rounded-lg bg-canvas px-2 py-1.5 text-2xs text-ink-2">
                        {output.filename_pattern}
                      </code>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <p className="p-4 text-sm text-ink-3">该应用未声明产出。</p>
            )}
          </section>

          <DocsPanel app={app} />

          {(app.description || app.stages.length > 0 || app.run_actions.length > 0) && (
            <details className="surface-card p-4">
              <summary className="cursor-pointer text-sm font-medium">说明与处理细节</summary>
              <div className="mt-3 space-y-3 text-xs leading-5 text-ink-3">
                {app.description && <p className="whitespace-pre-line">{app.description}</p>}
                {app.stages.length > 0 && (
                  <div>
                    <div className="font-medium text-ink-2">处理阶段</div>
                    <ol className="mt-1 space-y-1">
                      {app.stages.map((stage, index) => (
                        <li key={stage.id}>
                          {index + 1}. {stage.label}（{stage.weight}%）
                        </li>
                      ))}
                    </ol>
                  </div>
                )}
                {app.run_actions.length > 0 && (
                  <div>
                    <div className="font-medium text-ink-2">任务动作</div>
                    <ul className="mt-1 space-y-1">
                      {app.run_actions.map((action) => (
                        <li key={action.id}>
                          {action.label}
                          {action.hint ? `：${action.hint}` : ''}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {app.typical?.typical_elapsed_sec != null && (
                  <p>参考耗时：{fmtDur(app.typical.typical_elapsed_sec)}</p>
                )}
              </div>
            </details>
          )}
        </div>
      </div>
    </div>
  )
}

function AppDetail({ id }: { id: string | undefined }) {
  const appQuery = useApp(id)

  if (appQuery.isLoading) return <AppPageSkeleton />

  if (appQuery.isError || !appQuery.data) {
    return (
      <AppUnavailable
        id={id}
        message={messageOf(appQuery.error, '应用不存在或加载失败')}
        onRetry={() => void appQuery.refetch()}
      />
    )
  }

  return <AppWorkspace app={appQuery.data} />
}

export default function AppPage() {
  const { id } = useParams<{ id: string }>()
  return <AppDetail key={id ?? 'missing'} id={id} />
}
