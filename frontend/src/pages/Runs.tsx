import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router'
import {
  CircleAlert,
  ExternalLink,
  History,
  LoaderCircle,
  RefreshCw,
  Trash2,
  X,
} from 'lucide-react'

import { clearRuns, listRuns, runAction } from '@/api'
import type { Run, RunActionSpec } from '@/api/types'
import { RunPanel } from '@/components/RunPanel'
import { RunStatusBadge } from '@/components/RunStatusBadge'
import { Button } from '@/components/ui/button'
import { DatePicker } from '@/components/ui/date-picker'
import { SelectDropdown } from '@/components/ui/select-dropdown'
import { useRunStream } from '@/hooks/queries'
import { fmtDur, fmtTime } from '@/lib/format'
import { isRunActive } from '@/lib/run'

type StatusFilter = 'all' | 'queued' | 'running' | 'succeeded' | 'failed' | 'canceled'

const STATUS_FILTERS: { id: StatusFilter; label: string }[] = [
  { id: 'all', label: '全部' },
  { id: 'queued', label: '排队中' },
  { id: 'running', label: '运行中' },
  { id: 'succeeded', label: '已完成' },
  { id: 'failed', label: '失败' },
  { id: 'canceled', label: '已取消' },
]

function matchesFilter(run: Run, filter: StatusFilter): boolean {
  if (filter === 'all') return true
  if (filter === 'canceled') return run.status === 'canceled' || run.status === 'cancelled'
  return run.status === filter
}

function errorText(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback
}

function runTitle(run: Run): string {
  return run.app_name || run.app_id || '未命名应用'
}

export default function Runs() {
  const queryClient = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const [filter, setFilter] = useState<StatusFilter>('all')
  const [dateFilter, setDateFilter] = useState('')
  const [confirmingClear, setConfirmingClear] = useState(false)
  const [clearing, setClearing] = useState(false)
  const [clearError, setClearError] = useState<string | null>(null)
  const [clearMessage, setClearMessage] = useState<string | null>(null)
  const [actionBusy, setActionBusy] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const handleRunAction = async (runId: string, action: RunActionSpec) => {
    setActionBusy(`${runId}:${action.id}`)
    setActionError(null)
    try {
      const nextRun = await runAction(runId, action.id)
      await queryClient.invalidateQueries({ queryKey: ['runs'] })
      selectRun(nextRun.run_id)
    } catch (cause) {
      setActionError(errorText(cause, `${action.label}启动失败`))
    } finally {
      setActionBusy(null)
    }
  }

  const runsQuery = useQuery({
    queryKey: ['runs', { date: dateFilter }],
    queryFn: () =>
      listRuns({
        limit: 50,
        date_from: dateFilter || undefined,
        date_to: dateFilter || undefined,
      }),
    refetchInterval: (query) =>
      query.state.data?.some((run) => isRunActive(run.status)) ? 4000 : false,
  })

  const runs = runsQuery.data ?? []
  const counts = new Map<StatusFilter, number>()
  counts.set('all', runs.length)
  for (const item of STATUS_FILTERS) {
    if (item.id !== 'all') {
      counts.set(item.id, runs.filter((run) => matchesFilter(run, item.id)).length)
    }
  }
  const filteredRuns = runs.filter((run) => matchesFilter(run, filter))

  const selectedParam = searchParams.get('run_id')
  const selectedId = selectedParam ?? filteredRuns[0]?.run_id ?? null
  const selectedFromList = runs.find((run) => run.run_id === selectedId)
  const selectedQuery = useRunStream(selectedId)
  const selectedRun = selectedQuery.data ?? selectedFromList

  const selectRun = (id: string) => {
    const next = new URLSearchParams(searchParams)
    next.set('run_id', id)
    setSearchParams(next, { replace: true })
    setClearMessage(null)
  }

  const handleClear = async () => {
    setClearing(true)
    setClearError(null)
    setClearMessage(null)
    try {
      const result = await clearRuns()
      await queryClient.invalidateQueries({ queryKey: ['runs'] })
      const next = new URLSearchParams(searchParams)
      next.delete('run_id')
      setSearchParams(next, { replace: true })
      setConfirmingClear(false)
      setClearMessage(`已清空 ${result.cleared} 条历史记录`)
    } catch (cause) {
      setClearError(errorText(cause, '清空运行记录失败'))
    } finally {
      setClearing(false)
    }
  }

  const refreshClearActions = (
    <div className="flex items-center gap-2">
      <Button
        type="button"
        variant="outline"
        size="sm"
        disabled={runsQuery.isFetching}
        onClick={() => void runsQuery.refetch()}
      >
        {runsQuery.isFetching ? <LoaderCircle className="animate-spin" /> : <RefreshCw />}
        刷新
      </Button>
      <Button
        type="button"
        variant="outline"
        size="sm"
        disabled={clearing || runs.length === 0}
        onClick={() => {
          setConfirmingClear(true)
          setClearError(null)
          setClearMessage(null)
        }}
        className="text-danger hover:bg-danger-soft hover:border-danger/25"
      >
        <Trash2 />
        清空
      </Button>
    </div>
  )

  return (
    <div>
      {(confirmingClear || clearError || clearMessage) && (
        <div
          className={
            clearError
              ? 'mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-danger/25 bg-danger-soft/50 px-3 py-2 text-sm text-danger'
              : 'mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-hairline bg-white px-3 py-2 text-sm text-ink-2'
          }
        >
          {clearError ? (
            <span className="flex items-center gap-2">
              <CircleAlert className="size-4 shrink-0" />
              {clearError}
            </span>
          ) : confirmingClear ? (
            <span>清空会删除已结束的历史记录，正在运行的任务不受影响。确认清空？</span>
          ) : (
            <span>{clearMessage}</span>
          )}
          {confirmingClear && (
            <div className="flex gap-2">
              <Button
                type="button"
                size="xs"
                variant="outline"
                disabled={clearing}
                onClick={() => setConfirmingClear(false)}
              >
                取消
              </Button>
              <Button
                type="button"
                size="xs"
                disabled={clearing}
                onClick={() => void handleClear()}
                className="bg-danger text-white hover:bg-danger/90"
              >
                {clearing ? <LoaderCircle className="animate-spin" /> : <Trash2 />}
                确认清空
              </Button>
            </div>
          )}
        </div>
      )}

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <SelectDropdown
          label="按状态筛选"
          value={filter}
          onChange={(value) => setFilter(value as StatusFilter)}
          options={STATUS_FILTERS.map((item) => ({
            value: item.id,
            label: `${item.label} (${counts.get(item.id) ?? 0})`,
          }))}
          triggerClassName="min-w-[116px]"
        />
        <DatePicker
          value={dateFilter}
          onChange={setDateFilter}
          title={
            dateFilter ? `仅显示 ${dateFilter} 创建的任务` : '按创建日期筛选（仅保留最近 30 天）'
          }
        />
        {dateFilter && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => setDateFilter('')}
            aria-label="清除日期筛选"
          >
            <X />
            清除日期
          </Button>
        )}
      </div>

      {runsQuery.isPending && (
        <div className="surface-card flex items-center justify-center gap-2 px-6 py-14 text-sm text-ink-3">
          <LoaderCircle className="size-4 animate-spin" />
          正在读取运行记录…
        </div>
      )}

      {runsQuery.isError && (
        <div className="surface-card flex flex-col items-center px-6 py-12 text-center">
          <CircleAlert className="size-6 text-danger" aria-hidden="true" />
          <p className="mt-3 text-sm text-danger">
            {errorText(runsQuery.error, '运行记录加载失败')}
          </p>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="mt-4"
            onClick={() => void runsQuery.refetch()}
          >
            <RefreshCw />
            重试
          </Button>
        </div>
      )}

      {!runsQuery.isPending &&
        !runsQuery.isError &&
        runs.length === 0 &&
        (dateFilter ? (
          <section className="surface-card px-6 py-12 text-center text-sm text-ink-3">
            当前筛选下没有任务
          </section>
        ) : (
          <section className="surface-card flex flex-col items-center px-6 py-14 text-center">
            <span className="flex size-12 items-center justify-center rounded-2xl bg-brand-soft text-brand">
              <History size={22} aria-hidden="true" />
            </span>
            <h2 className="mt-4 text-base font-semibold">暂无运行记录</h2>
            <p className="mt-2 max-w-md text-sm leading-6 text-ink-3">
              从应用页开始一次处理后，任务状态、日志和产物会出现在这里。
            </p>
            <Button asChild variant="outline" size="sm" className="mt-4">
              <Link to="/apps/relation_table">前往关系表</Link>
            </Button>
          </section>
        ))}

      {(runsQuery.isPending || runsQuery.isError || runs.length === 0) && refreshClearActions}

      {!runsQuery.isPending && !runsQuery.isError && runs.length > 0 && (
        <div className="grid items-start gap-5 xl:grid-cols-[minmax(300px,380px)_minmax(0,1fr)]">
          <div className="flex min-w-0 flex-col gap-3">
            <section className="surface-card overflow-hidden" aria-label="运行列表">
              {actionError && (
                <div className="border-b border-danger/20 bg-danger-soft/50 px-4 py-2 text-xs text-danger">
                  {actionError}
                </div>
              )}
              {filteredRuns.length === 0 ? (
                <div className="px-5 py-12 text-center text-sm text-ink-3">当前筛选下没有任务</div>
              ) : (
                <ul className="divide-y divide-hairline">
                  {filteredRuns.map((run) => {
                    const selected = run.run_id === selectedId
                    return (
                      <li key={run.run_id} className={selected ? 'bg-brand-soft/40' : 'bg-white'}>
                        <div className="flex items-center gap-2 p-2.5">
                          <button
                            type="button"
                            onClick={() => selectRun(run.run_id)}
                            aria-pressed={selected}
                            className="min-w-0 flex-1 rounded-lg text-left outline-none focus-visible:ring-2 focus-visible:ring-brand/40"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="truncate text-sm font-medium text-ink">
                                {runTitle(run)}
                              </span>
                              <RunStatusBadge status={run.status} />
                            </div>
                            <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-2xs text-ink-3">
                              <span>{fmtTime(run.created_at ?? '')}</span>
                              <span>耗时 {fmtDur(run.elapsed_sec)}</span>
                              {(run.artifact_count ?? run.artifacts?.length ?? 0) > 0 && (
                                <span>{run.artifact_count ?? run.artifacts?.length} 个产物</span>
                              )}
                            </div>
                          </button>
                          {(run.actions ?? []).map((action) => (
                            <Button
                              key={action.id}
                              type="button"
                              size="xs"
                              disabled={actionBusy !== null}
                              title={action.hint || action.label}
                              onClick={() => void handleRunAction(run.run_id, action)}
                            >
                              {actionBusy === `${run.run_id}:${action.id}` ? (
                                <LoaderCircle className="animate-spin" />
                              ) : null}
                              {action.label}
                            </Button>
                          ))}
                          {run.app_id && (
                            <Link
                              to={`/apps/${encodeURIComponent(run.app_id)}`}
                              aria-label={`打开应用 ${runTitle(run)}`}
                              title="打开应用"
                              className="inline-flex size-7 shrink-0 items-center justify-center rounded-lg text-ink-3 hover:bg-canvas hover:text-brand"
                            >
                              <ExternalLink className="size-3.5" />
                            </Link>
                          )}
                        </div>
                      </li>
                    )
                  })}
                </ul>
              )}
            </section>
            {refreshClearActions}
          </div>

          <section className="surface-card min-w-0 p-4 sm:p-5" aria-label="运行详情">
            {selectedId ? (
              <>
                <div className="mb-3 flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-b border-hairline pb-3">
                  <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5">
                    <span className="text-2xs font-semibold tracking-[0.12em] text-ink-3 uppercase">
                      任务详情
                    </span>
                    {selectedRun && (
                      <>
                        <span className="mono text-2xs text-ink-3">{selectedRun.run_id}</span>
                        <span className="text-2xs text-ink-3">
                          耗时 {fmtDur(selectedRun.elapsed_sec)}
                        </span>
                      </>
                    )}
                  </div>
                  {selectedRun && <RunStatusBadge status={selectedRun.status} />}
                </div>
                {selectedQuery.isPending && !selectedRun && (
                  <div className="flex items-center gap-2 py-8 text-sm text-ink-3">
                    <LoaderCircle className="size-4 animate-spin" />
                    正在回查任务…
                  </div>
                )}
                {selectedQuery.isError && !selectedRun && (
                  <div className="rounded-xl border border-danger/25 bg-danger-soft/50 p-3 text-sm text-danger">
                    {errorText(selectedQuery.error, '任务详情加载失败')}
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      className="mt-2"
                      onClick={() => void selectedQuery.refetch()}
                    >
                      <RefreshCw />
                      重试
                    </Button>
                  </div>
                )}
                {selectedRun && (
                  <RunPanel
                    run={selectedRun}
                    showHeaderMeta={false}
                    onActionRun={(r) => selectRun(r.run_id)}
                  />
                )}
              </>
            ) : (
              <div className="py-12 text-center text-sm text-ink-3">选择左侧任务查看详情</div>
            )}
          </section>
        </div>
      )}
    </div>
  )
}
