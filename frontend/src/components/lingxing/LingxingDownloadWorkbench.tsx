import { useEffect, useMemo, useRef, useState, type CSSProperties } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useSearchParams } from 'react-router'
import {
  CalendarDays,
  CalendarRange,
  ChartColumn,
  Check,
  ChevronDown,
  CircleAlert,
  CircleCheck,
  CircleDot,
  Clock3,
  Download,
  Eye,
  FileSpreadsheet,
  FolderOpen,
  Hourglass,
  Info,
  ListChecks,
  LoaderCircle,
  LockKeyhole,
  Monitor,
  RefreshCw,
  Rocket,
  RotateCcw,
  ScrollText,
  Sparkles,
  Square,
  Table2,
  Workflow,
  X,
  type LucideIcon,
} from 'lucide-react'

import {
  artifactId,
  cancelRun,
  openArtifact,
  openRunOutput,
  preflight as requestPreflight,
  previewApp,
  runAction,
  startRun,
} from '@/api'
import type {
  AppSpec,
  Artifact,
  Preflight,
  PreflightCheck,
  PreviewGroup,
  Run,
  RunActionSpec,
  RunLog,
  SlotSpec,
} from '@/api'
import { MarkdownView } from '@/components/MarkdownView'
import { MockBadge } from '@/components/MockBadge'
import { useDoc, useRunStream } from '@/hooks/queries'
import { fmtBytes, fmtDur } from '@/lib/format'
import {
  isRunActive,
  isProgressIndeterminate,
  progressLabel,
  progressPercent,
  runErrorDetail,
  runErrorText,
  runStatusLabel,
  stageStatusLabel,
} from '@/lib/run'
import {
  buildInitialInputs,
  normalizeInputs,
  slotOptions,
  stringValue,
  validateSlots,
  type SlotErrors,
  type SlotValues,
} from '@/lib/slots'
import { cn } from '@/lib/utils'
import './lingxing-workbench.css'

/** 分组定义与后端 lingxing_download/web_task.py 的 JOB_* / ASIN_SITES 逐字一致。 */
interface DownloadGroup {
  id: string
  note: string
  detail: string
  color: string
  icon: LucideIcon
  slot?: 'sites' | 'sales_sites'
  siteOptions?: readonly (readonly [string, string])[]
}

const GROUPS: readonly DownloadGroup[] = [
  {
    id: '销量对比-周',
    note: '4×7 天 · 全站 · CNY',
    detail: '当前 / 环比 / 去年同期 / 去年环比,结束日 T-2',
    color: '#0071e3',
    icon: CalendarDays,
  },
  {
    id: '销量对比-月',
    note: '4 个整月 · 全站 · CNY',
    detail: '上月 / 上上月 / 去年同月 / 去年同月前一月',
    color: '#8e5bd9',
    icon: CalendarRange,
  },
  {
    id: '运营表',
    note: '每站 2 份(ASIN 30 天 + Listing)',
    detail: '每个选中站点导一份 30 天产品表现 ASIN 日数据 + 一份同站点 Listing',
    color: '#1f9d55',
    icon: Table2,
    slot: 'sites',
    siteOptions: [
      ['US', '美国'],
      ['JP', '日本'],
      ['MX', '墨西哥'],
      ['AE', '阿联酋'],
      ['SA', '沙特'],
    ],
  },
  {
    id: '关系表',
    note: 'Listing + 产品表现 + 销量统计',
    detail: '一次带齐三份原料:Listing 全站、产品表现 MSKU 14 天全站、销量统计 MSKU 分列 14 天全站',
    color: '#0b8fa8',
    icon: Workflow,
  },
  {
    id: '销量统计',
    note: '5 天 · CNY · 一站一文件',
    detail: '按销量统计站点每站一份(站点在 ERP 页面选择),MSKU 分列按天',
    color: '#c77c00',
    icon: ChartColumn,
    slot: 'sales_sites',
    siteOptions: [
      ['US', '美国'],
      ['DE', '德国'],
      ['AU', '澳洲'],
    ],
  },
]

const GROUP_IDS = GROUPS.map((group) => group.id)

const OPTION_META: Record<string, { title: string; description: string; icon: LucideIcon }> = {
  只建任务: {
    title: '只建任务',
    description: '建完拿到编号就结束',
    icon: Clock3,
  },
  一次跑完: {
    title: '一次跑完',
    description: '等生成并自动下载',
    icon: Hourglass,
  },
  '后台(不弹窗)': {
    title: '后台运行',
    description: '不弹出窗口',
    icon: Monitor,
  },
  显示窗口: {
    title: '显示窗口',
    description: '可见浏览器过程',
    icon: Eye,
  },
}

type BusyAction = 'preflight' | 'start' | null

function messageOf(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback
}

function splitCsv(value: unknown): string[] {
  return stringValue(value)
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean)
}

function checkFailed(check: PreflightCheck): boolean {
  return (
    check.ok === false ||
    ['failed', 'error', 'fail'].includes((check.status ?? '').toLowerCase()) ||
    ['error', 'failed', 'fail'].includes((check.level ?? '').toLowerCase())
  )
}

function unknownText(value: unknown): string {
  if (typeof value === 'string') return value
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}

function terminalStatus(status: string): boolean {
  return ['succeeded', 'failed', 'canceled', 'cancelled'].includes(status)
}

function stageTone(status: string): 'pending' | 'running' | 'succeeded' | 'failed' {
  if (status === 'succeeded' || status === 'done') return 'succeeded'
  if (status === 'running') return 'running'
  if (status === 'failed' || status === 'canceled' || status === 'cancelled') return 'failed'
  return 'pending'
}

function artifactTitle(artifact: Artifact): string {
  return artifact.filename || artifact.path || artifactId(artifact) || '未命名产物'
}

function artifactSheets(artifact: Artifact): string[] {
  return (artifact.sheets ?? [])
    .map((sheet) => {
      if (typeof sheet === 'string') return sheet
      if (typeof sheet === 'object' && sheet !== null) {
        const record = sheet as Record<string, unknown>
        const name = record.name ?? record.title ?? record.sheet
        if (typeof name === 'string') return name
      }
      return unknownText(sheet)
    })
    .filter(Boolean)
}

function groupVars(group: DownloadGroup): CSSProperties {
  return {
    '--lx-group-color': group.color,
    '--lx-group-soft': `${group.color}55`,
    '--lx-group-tint': `${group.color}14`,
  } as CSSProperties
}

function formatLogTime(log: RunLog, index: number): string {
  if (log.ts) {
    const segment = log.ts.slice(11, 19)
    if (segment) return segment
  }
  return String(index + 1).padStart(2, '0')
}

export interface LingxingDownloadWorkbenchProps {
  app: AppSpec
}

export function LingxingDownloadWorkbench({ app }: LingxingDownloadWorkbenchProps) {
  const queryClient = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const jobsSlot = app.slots.find((slot) => slot.id === 'jobs')
  const sitesSlot = app.slots.find((slot) => slot.id === 'sites')
  const salesSitesSlot = app.slots.find((slot) => slot.id === 'sales_sites')
  const modeSlot = app.slots.find((slot) => slot.id === 'mode')
  const browserSlot = app.slots.find((slot) => slot.id === 'browser')
  const hiddenSlots = new Set(['jobs', 'sites', 'sales_sites', 'manifest'])
  const extraSlots = app.slots.filter(
    (slot) => !hiddenSlots.has(slot.id) && slot.id !== 'mode' && slot.id !== 'browser',
  )

  const [inputs, setInputs] = useState<SlotValues>(() => buildInitialInputs(app.slots))
  const [errors, setErrors] = useState<SlotErrors>({})
  const [preflightResult, setPreflightResult] = useState<Preflight | null>(null)
  const [busy, setBusy] = useState<BusyAction>(null)
  const [actionError, setActionError] = useState('')
  const [previewGroups, setPreviewGroups] = useState<PreviewGroup[]>([])
  const [previewTotal, setPreviewTotal] = useState<number | undefined>(undefined)
  const [previewLoading, setPreviewLoading] = useState(false)
  const [previewError, setPreviewError] = useState('')
  const [expandedGroup, setExpandedGroup] = useState<string | null>(GROUP_IDS[0] ?? null)
  const [docOpen, setDocOpen] = useState(false)

  const runId = searchParams.get('run_id')
  const runQuery = useRunStream(runId)
  const docQuery = useDoc(docOpen ? app.id : undefined)

  const selectedJobs = useMemo(() => {
    const picked = splitCsv(inputs.jobs ?? jobsSlot?.default).filter((job) =>
      GROUP_IDS.includes(job),
    )
    return picked.length > 0 ? picked : [GROUP_IDS[0] ?? '销量对比-周']
  }, [inputs.jobs, jobsSlot?.default])

  const sitesValue = stringValue(inputs.sites ?? sitesSlot?.default)
  const salesSitesValue = stringValue(inputs.sales_sites ?? salesSitesSlot?.default)
  const previewKey = `${selectedJobs.join(',')}|${sitesValue}|${salesSitesValue}`

  useEffect(() => {
    let cancelled = false
    const timer = window.setTimeout(() => {
      setPreviewLoading(true)
      void previewApp(app.id, {
        jobs: selectedJobs.join(','),
        sites: sitesValue,
        sales_sites: salesSitesValue,
      })
        .then((result) => {
          if (cancelled) return
          setPreviewGroups(result.groups ?? [])
          setPreviewTotal(result.total)
          setPreviewError('')
        })
        .catch((cause: unknown) => {
          if (cancelled) return
          setPreviewError(messageOf(cause, '预览失败,请稍后重试'))
        })
        .finally(() => {
          if (!cancelled) setPreviewLoading(false)
        })
    }, 200)
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [app.id, previewKey])

  const selectedSet = new Set(selectedJobs)
  const selectedGroupCount = selectedJobs.length
  const totalGroups = GROUPS.length
  const fallbackTotal = previewGroups.reduce((sum, group) => sum + group.count, 0)
  const displayTotal = previewTotal ?? fallbackTotal

  function updateSlot(slotId: string, value: unknown) {
    setInputs((current) => ({ ...current, [slotId]: value }))
    setErrors((current) => {
      if (!current[slotId]) return current
      const next = { ...current }
      delete next[slotId]
      return next
    })
    setPreflightResult(null)
    setActionError('')
  }

  function selectedSites(slotId: 'sites' | 'sales_sites'): string[] {
    const slot = slotId === 'sites' ? sitesSlot : salesSitesSlot
    const picked = splitCsv(inputs[slotId] ?? slot?.default).map((code) => code.toUpperCase())
    if (picked.length > 0) return picked
    const group = GROUPS.find((item) => item.slot === slotId)
    return (group?.siteOptions ?? []).map(([code]) => code)
  }

  function toggleJob(job: string) {
    const next = selectedSet.has(job)
      ? selectedJobs.filter((item) => item !== job)
      : [...selectedJobs, job]
    // 至少保留一个分组，避免后端回退默认值与界面不一致
    const ordered = GROUP_IDS.filter((id) => (next.length > 0 ? next : [job]).includes(id))
    updateSlot('jobs', ordered.join(','))
    if (!selectedSet.has(job)) setExpandedGroup(job)
  }

  function toggleAll() {
    updateSlot('jobs', GROUP_IDS.join(','))
    setExpandedGroup(null)
  }

  function resetAll() {
    updateSlot('jobs', GROUP_IDS[0] ?? '销量对比-周')
    updateSlot('sites', sitesSlot?.default ?? '')
    updateSlot('sales_sites', salesSitesSlot?.default ?? '')
    setExpandedGroup(GROUP_IDS[0] ?? null)
  }

  function toggleSite(slotId: 'sites' | 'sales_sites', code: string) {
    const current = selectedSites(slotId)
    const next = current.includes(code)
      ? current.filter((item) => item !== code)
      : [...current, code]
    updateSlot(slotId, (next.length > 0 ? next : [code]).join(','))
  }

  function validate(): SlotValues | null {
    const nextErrors = validateSlots(app.slots, inputs)
    setErrors(nextErrors)
    if (Object.keys(nextErrors).length > 0) {
      setPreflightResult(null)
      setActionError('请先补全或修正标出的输入项。')
      return null
    }
    const normalized = normalizeInputs(app.slots, inputs)
    normalized.jobs = selectedJobs.join(',')
    normalized.sites = selectedSites('sites').join(',')
    normalized.sales_sites = selectedSites('sales_sites').join(',')
    return normalized
  }

  async function runPreflight(normalized: SlotValues): Promise<Preflight | null> {
    const result = await requestPreflight(app.id, normalized)
    setPreflightResult(result)
    if (!result.ok) {
      const nextErrors: SlotErrors = {}
      for (const check of result.checks) {
        if (checkFailed(check) && check.slot_id) {
          nextErrors[check.slot_id] = check.message || '检查未通过'
        }
      }
      if (Object.keys(nextErrors).length > 0) setErrors(nextErrors)
      setActionError('预检未通过，请按提示修正后再开始。')
    }
    return result
  }

  async function handlePreflight() {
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

  async function handleStart() {
    setActionError('')
    const normalized = validate()
    if (!normalized) return
    setBusy('start')
    try {
      let result: Preflight | null
      try {
        result = await runPreflight(normalized)
      } catch (error) {
        setPreflightResult(null)
        setActionError(messageOf(error, '预检失败，请稍后重试'))
        return
      }
      if (!result?.ok) return
      try {
        const run = await startRun(app.id, normalized)
        const next = new URLSearchParams(searchParams)
        next.set('run_id', run.run_id)
        setSearchParams(next, { replace: true })
        void queryClient.invalidateQueries({ queryKey: ['runs'] })
      } catch (error) {
        setActionError(messageOf(error, '任务启动失败，请稍后重试'))
      }
    } finally {
      setBusy(null)
    }
  }

  function handleCloseRun() {
    const next = new URLSearchParams(searchParams)
    next.delete('run_id')
    setSearchParams(next, { replace: true })
  }

  function handleActionRun(run: Run) {
    const next = new URLSearchParams(searchParams)
    next.set('run_id', run.run_id)
    setSearchParams(next)
    void queryClient.invalidateQueries({ queryKey: ['runs'] })
  }

  const activeBusy = busy !== null
  const modeValue = stringValue(inputs.mode ?? modeSlot?.default)
  const browserValue = stringValue(inputs.browser ?? browserSlot?.default)
  const currentModeMeta = OPTION_META[modeValue]

  return (
    <div className="lx-workbench">
      <section className="lx-hero">
        <div className="lx-hero-inner">
          <div className="lx-hero-copy">
            <div className="flex flex-wrap items-center gap-2">
              <span className="lx-hero-eyebrow">
                <Sparkles className="size-3.5" />
                LINGXING ERP · 导出工作台
              </span>
              <MockBadge />
            </div>
            <h1 className="lx-hero-title">{app.name}</h1>
            <p className="lx-hero-subtitle">
              勾要下的分组,展开先看会下哪些文件;一次浏览器会话按顺序建完只登录一次,同账号任务自动排队串行。默认「只建任务」,生成好后回来点「下载」即可。
            </p>
            <div className="lx-hero-steps" aria-hidden="true">
              <span className="lx-step-chip">
                <span className="lx-step-index">1</span>
                勾分组
              </span>
              <span className="lx-step-arrow">→</span>
              <span className="lx-step-chip">
                <span className="lx-step-index">2</span>
                看清单
              </span>
              <span className="lx-step-arrow">→</span>
              <span className="lx-step-chip">
                <span className="lx-step-index">3</span>
                建任务
              </span>
              <span className="lx-step-arrow">→</span>
              <span className="lx-step-chip">
                <span className="lx-step-index">4</span>
                下载
              </span>
            </div>
          </div>
          <div className="lx-hero-metrics">
            <div className="lx-metric">
              <div className="lx-metric-value">
                {selectedGroupCount}
                <span className="lx-metric-unit">/ {totalGroups} 组</span>
              </div>
              <div className="lx-metric-label">已选分组</div>
            </div>
            <div className="lx-metric lx-metric-accent">
              <div className="lx-metric-value">
                {previewLoading && previewTotal === undefined ? '—' : displayTotal}
                <span className="lx-metric-unit">个文件</span>
              </div>
              <div className="lx-metric-label">预计下载</div>
            </div>
            <div className="lx-metric">
              <div className="lx-metric-value text-[17px]! leading-8!">
                {(currentModeMeta?.title ?? modeValue) || '只建任务'}
              </div>
              <div className="lx-metric-label">{browserValue || '后台(不弹窗)'}</div>
            </div>
          </div>
        </div>
      </section>

      {runId && (
        <LingxingTaskTrack
          run={runQuery.data}
          loading={runQuery.isLoading}
          error={runQuery.isError ? messageOf(runQuery.error, '任务加载失败') : ''}
          onRetry={() => void runQuery.refetch()}
          onClose={handleCloseRun}
          onActionRun={handleActionRun}
        />
      )}

      <div className="lx-workbench-grid">
        <div className="lx-column">
          <section className="lx-panel">
            <div className="lx-panel-head">
              <div className="lx-panel-title-wrap">
                <span className="lx-panel-icon">
                  <ListChecks className="size-[18px]" />
                </span>
                <div>
                  <h2 className="lx-panel-title">选择要导出的分组</h2>
                  <p className="lx-panel-subtitle">
                    可多选 · 一次登录按顺序建完 · 同一账号自动排队串行
                  </p>
                </div>
              </div>
              <div className="lx-panel-actions">
                <span className="lx-count-pill">
                  已选 <b className="text-ink">{selectedGroupCount}</b> / {totalGroups} 组
                  <span className="mx-1 text-ink-3/50">·</span>共{' '}
                  <b className="text-ink">{displayTotal}</b> 个文件
                </span>
                <button
                  type="button"
                  className="lx-text-btn"
                  disabled={selectedGroupCount === totalGroups}
                  onClick={toggleAll}
                >
                  全选
                </button>
                <button type="button" className="lx-text-btn" onClick={resetAll}>
                  <RotateCcw className="size-3" />
                  重置
                </button>
              </div>
            </div>
            <div className="lx-group-list">
              {previewError && (
                <div className="lx-hint-bar" data-tone="warn">
                  <CircleAlert className="mt-0.5 size-3.5 shrink-0" />
                  <span>文件清单预览暂时不可用:{previewError}(不影响建任务)</span>
                </div>
              )}
              {GROUPS.map((group) => {
                const on = selectedSet.has(group.id)
                const expanded = expandedGroup === group.id
                const previewGroup = previewGroups.find((item) => item.id === group.id)
                const currentSites = group.slot ? selectedSites(group.slot) : []
                const GroupIcon = group.icon
                const count = previewGroup?.count ?? 0
                return (
                  <div
                    key={group.id}
                    className="lx-group-card"
                    data-selected={on ? 'true' : 'false'}
                    style={groupVars(group)}
                  >
                    <div className="lx-group-stripe" />
                    <div className="lx-group-trigger">
                      <button
                        type="button"
                        aria-pressed={on}
                        onClick={() => toggleJob(group.id)}
                        className="lx-group-select"
                      >
                        <span className="lx-group-check" aria-hidden="true">
                          {on && <Check className="size-3" />}
                        </span>
                        <span className="lx-group-icon" aria-hidden="true">
                          <GroupIcon className="size-[15px]" />
                        </span>
                        <span className="lx-group-text">
                          <span className="lx-group-name-row">
                            <span className="lx-group-name">{group.id}</span>
                            {group.slot && (
                              <span className="lx-group-tag">
                                {group.slot === 'sites' ? 'ASIN 站点' : '销量统计站点'}
                              </span>
                            )}
                          </span>
                          <span className="lx-group-note">{group.note}</span>
                        </span>
                      </button>
                      <div className="lx-group-right">
                        <span className="lx-count-pill">
                          {previewGroup ? `${count} 个文件` : previewLoading ? '计算中…' : '—'}
                        </span>
                        <button
                          type="button"
                          className="lx-text-btn"
                          aria-expanded={expanded}
                          aria-label={`${expanded ? '收起' : '展开'} ${group.id} 文件清单`}
                          onClick={() => setExpandedGroup(expanded ? null : group.id)}
                        >
                          {expanded ? '收起' : '展开'}
                          <ChevronDown className="lx-chevron size-3.5" data-open={expanded} />
                        </button>
                      </div>
                    </div>
                    {expanded && (
                      <div className="lx-group-detail">
                        <p className="lx-group-desc">{group.detail}</p>
                        {group.slot && group.siteOptions && (
                          <div className="lx-site-row" role="group" aria-label={`${group.id}站点`}>
                            <span className="lx-site-label">站点范围</span>
                            {group.siteOptions.map(([code, label]) => {
                              const active = currentSites.includes(code)
                              return (
                                <button
                                  key={code}
                                  type="button"
                                  aria-pressed={active}
                                  className="lx-site-chip"
                                  data-active={active}
                                  onClick={() => toggleSite(group.slot!, code)}
                                >
                                  {label} {code}
                                </button>
                              )
                            })}
                          </div>
                        )}
                        {previewGroup && previewGroup.files.length > 0 ? (
                          <div className="lx-file-list">
                            {previewGroup.files.map((item, index) => (
                              <div className="lx-file-row" key={`${item.file}-${index}`}>
                                <span className="lx-file-icon" aria-hidden="true">
                                  <FileSpreadsheet className="size-3" />
                                </span>
                                <div className="lx-file-body">
                                  <div className="lx-file-top">
                                    <span className="lx-file-label">{item.label || item.kind}</span>
                                    <span className="lx-file-meta">
                                      {item.window && <span>{item.window}</span>}
                                      {item.sites && <span>{item.sites}</span>}
                                    </span>
                                  </div>
                                  <div className="lx-file-name">{item.file}</div>
                                </div>
                              </div>
                            ))}
                          </div>
                        ) : (
                          <div className="px-1 py-2 text-2xs text-ink-3">
                            {previewLoading ? '正在计算将下载的文件名…' : '暂无文件名预览'}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          </section>

          <section className="lx-panel">
            <div className="lx-panel-head">
              <div className="lx-panel-title-wrap">
                <span className="lx-panel-icon">
                  <Monitor className="size-[18px]" />
                </span>
                <div>
                  <h2 className="lx-panel-title">运行方式与浏览器</h2>
                  <p className="lx-panel-subtitle">默认后台只建任务,首次登录会自动弹窗</p>
                </div>
              </div>
            </div>
            <div className="lx-options-body">
              {modeSlot && (
                <OptionBlock
                  slot={modeSlot}
                  value={modeValue}
                  error={errors[modeSlot.id]}
                  onChange={(value) => updateSlot(modeSlot.id, value)}
                />
              )}
              {browserSlot && (
                <OptionBlock
                  slot={browserSlot}
                  value={browserValue}
                  error={errors[browserSlot.id]}
                  onChange={(value) => updateSlot(browserSlot.id, value)}
                />
              )}
              {extraSlots.map((slot) => (
                <GenericSlotBlock
                  key={slot.id}
                  slot={slot}
                  value={inputs[slot.id]}
                  error={errors[slot.id]}
                  onChange={(value) => updateSlot(slot.id, value)}
                />
              ))}
            </div>
          </section>
        </div>

        <aside className="lx-column">
          <section className="lx-launch">
            <div className="lx-launch-head">
              <div className="lx-launch-kicker">LAUNCH PLAN</div>
              <h2 className="lx-launch-title">本次导出清单</h2>
              <div className="lx-launch-summary">
                <span className="lx-launch-big">
                  {previewLoading && previewTotal === undefined ? '—' : displayTotal}
                </span>
                <span className="lx-launch-summary-text">
                  个文件 · {selectedGroupCount} / {totalGroups} 组
                </span>
              </div>
              <div className="lx-manifest-preview">
                <span className="lx-manifest-label">已选分组</span>
                {selectedJobs.map((job) => {
                  const group = GROUPS.find((item) => item.id === job)
                  const count = previewGroups.find((item) => item.id === job)?.count ?? 0
                  return (
                    <div className="lx-manifest-item" key={job}>
                      <span
                        className="lx-manifest-dot"
                        style={{ '--lx-item-color': group?.color } as CSSProperties}
                      />
                      <span className="lx-manifest-name">{job}</span>
                      <span className="lx-manifest-count">{count} 个</span>
                    </div>
                  )
                })}
              </div>
            </div>
            <div className="lx-launch-body">
              {actionError && (
                <div className="lx-hint-bar mb-3" data-tone="error" role="alert">
                  <CircleAlert className="mt-0.5 size-3.5 shrink-0" />
                  <span>{actionError}</span>
                </div>
              )}
              {preflightResult && <PreflightSummary result={preflightResult} />}
              <button
                type="button"
                className="lx-launch-action"
                disabled={activeBusy}
                onClick={() => void handleStart()}
              >
                {busy === 'start' ? (
                  <LoaderCircle className="size-4 animate-spin" />
                ) : (
                  <Rocket className="size-4" />
                )}
                {busy === 'start' ? '正在预检并创建…' : '创建导出任务'}
              </button>
              <button
                type="button"
                className="lx-launch-secondary"
                disabled={activeBusy}
                onClick={() => void handlePreflight()}
              >
                {busy === 'preflight' ? (
                  <LoaderCircle className="size-3.5 animate-spin" />
                ) : (
                  <CircleCheck className="size-3.5" />
                )}
                {busy === 'preflight' ? '正在预检…' : '仅预检'}
              </button>
              <div className="lx-launch-note">
                <Info className="mt-0.5 size-3.5 shrink-0" />
                <span>
                  建任务会先自动预检;默认「只建任务」建完拿编号就结束,报告生成好后在任务卡片点「下载」补下载即可。
                </span>
              </div>
            </div>
          </section>

          <section className="lx-info-card">
            <div className="lx-info-head">
              <LockKeyhole className="size-4 text-brand" />
              登录与串行说明
            </div>
            <div className="lx-info-list">
              <div className="lx-info-item">
                <span className="lx-info-dot" />
                <span>多选分组 = 一次浏览器会话里按顺序建完,只登录一次。</span>
              </div>
              <div className="lx-info-item">
                <span className="lx-info-dot" />
                <span>同一 ERP 账号 / 同一 Chrome profile 自动排队串行,不会同时开两个任务。</span>
              </div>
              <div className="lx-info-item">
                <span className="lx-info-dot" />
                <span>运行期间不要手动关闭自动打开的 Chrome 窗口。</span>
              </div>
            </div>
          </section>

          <section className="lx-info-card">
            <div className="lx-info-head">
              <ScrollText className="size-4 text-brand" />
              产物与交付
            </div>
            <div className="lx-info-list">
              {app.outputs.map((output) => (
                <div className="lx-info-item" key={output.id}>
                  <span className="lx-info-dot" />
                  <span>
                    <b className="font-medium text-ink-2">{output.label}</b>
                    {output.description ? `:${output.description}` : ''}
                  </span>
                </div>
              ))}
            </div>
          </section>
        </aside>
      </div>

      <section className="lx-panel">
        <div className="lx-panel-head">
          <div className="lx-panel-title-wrap">
            <span className="lx-panel-icon">
              <ScrollText className="size-[18px]" />
            </span>
            <div>
              <h2 className="lx-panel-title">导出手册与细节</h2>
              <p className="lx-panel-subtitle">使用说明、两阶段编排与常见问题</p>
            </div>
          </div>
          <div className="lx-panel-actions">
            <button
              type="button"
              className="lx-text-btn"
              aria-expanded={docOpen}
              onClick={() => setDocOpen((value) => !value)}
            >
              {docOpen ? '收起说明' : '查看说明'}
              <ChevronDown className="lx-chevron size-3.5" data-open={docOpen} />
            </button>
          </div>
        </div>
        {docOpen && (
          <div className="px-5 py-4">
            {app.description && (
              <div className="mb-4 rounded-xl border border-hairline bg-canvas/60 p-4">
                <MarkdownView markdown={app.description} />
              </div>
            )}
            {docQuery.isLoading && (
              <div className="flex items-center gap-2 py-4 text-sm text-ink-3">
                <LoaderCircle className="size-4 animate-spin" />
                正在读取文档…
              </div>
            )}
            {docQuery.isError && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-danger/20 bg-danger-soft/50 p-3 text-sm text-danger">
                <span>{messageOf(docQuery.error, '文档加载失败')}</span>
                <button
                  type="button"
                  className="lx-text-btn"
                  onClick={() => void docQuery.refetch()}
                >
                  <RefreshCw className="size-3.5" />
                  重试
                </button>
              </div>
            )}
            {!docQuery.isLoading &&
              !docQuery.isError &&
              (docQuery.data?.markdown?.trim() ? (
                <MarkdownView markdown={docQuery.data.markdown} />
              ) : (
                <p className="text-sm text-ink-3">暂无文档</p>
              ))}
          </div>
        )}
      </section>
    </div>
  )
}

function OptionBlock({
  slot,
  value,
  error,
  onChange,
}: {
  slot: SlotSpec
  value: string
  error?: string
  onChange: (value: string) => void
}) {
  const options = slotOptions(slot).map((option) => ({
    label: option.label,
    value: String(option.value),
  }))
  return (
    <div>
      <div className="lx-option-row">
        <div>
          <div className="lx-option-label">{slot.label}</div>
          {slot.hint && <div className="lx-option-desc">{slot.hint}</div>}
        </div>
        <div className="lx-segmented" role="radiogroup" aria-label={slot.label}>
          {options.map((option) => {
            const meta = OPTION_META[option.value]
            const active = option.value === value
            const Icon = meta?.icon ?? CircleDot
            return (
              <button
                key={option.value}
                type="button"
                role="radio"
                aria-checked={active}
                className="lx-segment"
                data-active={active ? 'true' : 'false'}
                title={meta?.description ?? option.label}
                onClick={() => onChange(option.value)}
              >
                <Icon className="size-3.5" />
                {meta?.title ?? option.label}
              </button>
            )
          })}
        </div>
      </div>
      <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-2xs text-ink-3">
        {options.map((option) => {
          const meta = OPTION_META[option.value]
          if (!meta?.description) return null
          return (
            <span key={option.value}>
              {meta.title}:{meta.description}
            </span>
          )
        })}
      </div>
      {error && <p className="mt-1.5 text-2xs text-danger">{error}</p>}
    </div>
  )
}

function GenericSlotBlock({
  slot,
  value,
  error,
  onChange,
}: {
  slot: SlotSpec
  value: unknown
  error?: string
  onChange: (value: unknown) => void
}) {
  const options = slotOptions(slot)
  return (
    <div>
      <div className="lx-option-label">{slot.label}</div>
      {slot.hint && <div className="lx-option-desc">{slot.hint}</div>}
      {slot.kind === 'select' ? (
        <div className="lx-segmented mt-2" role="radiogroup" aria-label={slot.label}>
          {options.map((option) => {
            const optionValue = String(option.value)
            return (
              <button
                key={optionValue}
                type="button"
                role="radio"
                aria-checked={optionValue === stringValue(value)}
                className="lx-segment"
                data-active={optionValue === stringValue(value)}
                onClick={() => onChange(option.value)}
              >
                {option.label}
              </button>
            )
          })}
        </div>
      ) : (
        <input
          className="mt-2 h-8 w-full rounded-lg border border-input bg-white px-2.5 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
          value={stringValue(value)}
          placeholder={slot.placeholder ?? ''}
          onChange={(event) => onChange(event.target.value)}
        />
      )}
      {error && <p className="mt-1.5 text-2xs text-danger">{error}</p>}
    </div>
  )
}

function PreflightSummary({ result }: { result: Preflight }) {
  const failed = result.checks.filter(checkFailed)
  return (
    <div
      className={cn(
        'mb-3 rounded-xl border px-3 py-2.5 text-xs leading-5',
        result.ok
          ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
          : 'border-rose-200 bg-rose-50 text-rose-800',
      )}
    >
      <div className="flex items-center gap-1.5 font-semibold">
        {result.ok ? (
          <CircleCheck className="size-3.5 shrink-0" />
        ) : (
          <CircleAlert className="size-3.5 shrink-0" />
        )}
        {result.ok ? '预检通过,可以创建导出任务' : `预检未通过(${failed.length} 项)`}
      </div>
      {result.checks.length > 0 && (
        <ul className="mt-1.5 space-y-1">
          {result.checks.map((check, index) => (
            <li key={`${check.slot_id ?? check.id ?? index}`} className="flex items-start gap-1.5">
              {checkFailed(check) ? (
                <CircleAlert className="mt-0.5 size-3 shrink-0" />
              ) : (
                <CircleCheck className="mt-0.5 size-3 shrink-0 opacity-70" />
              )}
              <span className="min-w-0 break-words">
                {check.label ? `${check.label}:` : ''}
                {check.message || (checkFailed(check) ? '检查未通过' : '正常')}
              </span>
            </li>
          ))}
        </ul>
      )}
      {result.warnings.length > 0 && (
        <details className="mt-1.5">
          <summary className="cursor-pointer font-medium">
            查看 {result.warnings.length} 条提示
          </summary>
          <pre className="mono mt-1 overflow-auto whitespace-pre-wrap text-2xs">
            {unknownText(result.warnings)}
          </pre>
        </details>
      )}
    </div>
  )
}

function LingxingTaskTrack({
  run,
  loading,
  error,
  onRetry,
  onClose,
  onActionRun,
}: {
  run: Run | undefined
  loading: boolean
  error: string
  onRetry: () => void
  onClose: () => void
  onActionRun: (run: Run) => void
}) {
  const queryClient = useQueryClient()
  const [busyAction, setBusyAction] = useState<string | null>(null)
  const [feedback, setFeedback] = useState<{ tone: 'ok' | 'danger'; text: string } | null>(null)
  const logEndRef = useRef<HTMLDivElement>(null)

  const logs = run?.logs ?? run?.recent_logs ?? []
  useEffect(() => {
    logEndRef.current?.scrollIntoView({ block: 'nearest' })
  }, [logs.length])

  async function refresh(id: string) {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['run', id] }),
      queryClient.invalidateQueries({ queryKey: ['runs'] }),
    ])
  }

  async function handleCancel() {
    if (!run) return
    setBusyAction('cancel')
    setFeedback(null)
    try {
      await cancelRun(run.run_id)
      await refresh(run.run_id)
      setFeedback({ tone: 'ok', text: '已发送取消请求' })
    } catch (cause) {
      setFeedback({ tone: 'danger', text: messageOf(cause, '取消任务失败') })
    } finally {
      setBusyAction(null)
    }
  }

  async function handleOpenOutput() {
    if (!run) return
    setBusyAction('output')
    setFeedback(null)
    try {
      await openRunOutput(run.run_id)
      setFeedback({ tone: 'ok', text: '已打开产物目录' })
    } catch (cause) {
      setFeedback({ tone: 'danger', text: messageOf(cause, '打开产物目录失败') })
    } finally {
      setBusyAction(null)
    }
  }

  async function handleRunAction(action: RunActionSpec) {
    if (!run) return
    setBusyAction(`action-${action.id}`)
    setFeedback(null)
    try {
      const nextRun = await runAction(run.run_id, action.id)
      await refresh(run.run_id)
      void queryClient.invalidateQueries({ queryKey: ['run', nextRun.run_id] })
      setFeedback({ tone: 'ok', text: `已启动「${action.label}」任务 (${nextRun.run_id})` })
      onActionRun(nextRun)
    } catch (cause) {
      setFeedback({ tone: 'danger', text: messageOf(cause, `${action.label}启动失败`) })
    } finally {
      setBusyAction(null)
    }
  }

  async function handleArtifact(artifact: Artifact, action: 'open' | 'reveal') {
    const id = artifactId(artifact)
    if (!id) return
    setBusyAction(`artifact-${id}-${action}`)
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
        text: messageOf(cause, action === 'open' ? '打开产物失败' : '定位产物失败'),
      })
    } finally {
      setBusyAction(null)
    }
  }

  if (loading) {
    return (
      <section className="lx-task-banner">
        <div className="lx-task-head">
          <div className="lx-task-status">
            <span className="lx-status-orb">
              <LoaderCircle className="size-[18px] animate-spin" />
            </span>
            <div>
              <div className="lx-status-title">正在回查任务…</div>
              <div className="lx-status-meta">马上就好</div>
            </div>
          </div>
          <div className="lx-task-actions">
            <button type="button" className="lx-task-btn" onClick={onClose}>
              <X className="size-3.5" />
              关闭此任务
            </button>
          </div>
        </div>
      </section>
    )
  }

  if (error || !run) {
    return (
      <section className="lx-task-banner" data-status="failed">
        <div className="lx-task-head">
          <div className="lx-task-status">
            <span className="lx-status-orb">
              <CircleAlert className="size-[18px]" />
            </span>
            <div>
              <div className="lx-status-title">任务加载失败</div>
              <div className="lx-status-meta">{error || '暂无任务数据'}</div>
            </div>
          </div>
          <div className="lx-task-actions">
            <button type="button" className="lx-task-btn" onClick={onRetry}>
              <RefreshCw className="size-3.5" />
              重试
            </button>
            <button type="button" className="lx-task-btn" onClick={onClose}>
              <X className="size-3.5" />
              关闭此任务
            </button>
          </div>
        </div>
      </section>
    )
  }

  const active = isRunActive(run.status)
  const succeeded = run.status === 'succeeded'
  const failed = run.status === 'failed' || run.status === 'canceled' || run.status === 'cancelled'
  const percent = progressPercent(run)
  const indeterminate = isProgressIndeterminate(run)
  const label = progressLabel(run) || runStatusLabel(run.status)
  const stages = run.stages ?? []
  const artifacts = run.artifacts ?? []
  const actions = run.actions ?? []
  const warnings = run.warnings ?? []
  const errorText = runErrorText(run.error)
  const errorDetail = runErrorDetail(run.error)
  const downloadAction = actions.find((action) => action.id === 'download')
  const otherActions = actions.filter((action) => action.id !== 'download')

  return (
    <section className="lx-task-banner" data-status={run.status}>
      <div className="lx-task-progress-line">
        <div
          className="lx-task-progress-fill"
          data-status={run.status}
          data-indeterminate={indeterminate}
          style={{ width: indeterminate ? undefined : `${percent ?? (succeeded ? 100 : 0)}%` }}
        />
      </div>
      <div className="lx-task-head">
        <div className="lx-task-status">
          <span className="lx-status-orb">
            {active ? (
              <LoaderCircle className="size-[18px] animate-spin" />
            ) : succeeded ? (
              <CircleCheck className="size-[18px]" />
            ) : (
              <CircleAlert className="size-[18px]" />
            )}
          </span>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="lx-status-title">
                {run.status === 'queued'
                  ? '排队中 · 同账号任务将自动串行'
                  : run.status === 'running'
                    ? '导出任务进行中'
                    : succeeded
                      ? downloadAction
                        ? '任务已完成 · 可下载报告'
                        : '任务已完成'
                      : failed
                        ? '任务未完成'
                        : runStatusLabel(run.status)}
              </span>
              <span className="lx-count-pill">{label}</span>
            </div>
            <div className="lx-status-meta">
              <span className="mono">{run.run_id}</span>
              <span className="mx-1.5 text-ink-3/40">·</span>
              耗时 {fmtDur(run.elapsed_sec)}
              {percent !== null && (
                <>
                  <span className="mx-1.5 text-ink-3/40">·</span>
                  {Math.round(percent)}%
                </>
              )}
            </div>
          </div>
        </div>
        <div className="lx-task-actions">
          {downloadAction && (
            <button
              type="button"
              className="lx-task-btn lx-task-btn-primary"
              disabled={busyAction !== null}
              title={downloadAction.hint || downloadAction.label}
              onClick={() => void handleRunAction(downloadAction)}
            >
              {busyAction === `action-${downloadAction.id}` ? (
                <LoaderCircle className="size-3.5 animate-spin" />
              ) : (
                <Download className="size-3.5" />
              )}
              {busyAction === `action-${downloadAction.id}`
                ? `${downloadAction.label}中…`
                : downloadAction.label}
            </button>
          )}
          {otherActions.map((action) => (
            <button
              key={action.id}
              type="button"
              className="lx-task-btn"
              disabled={busyAction !== null}
              title={action.hint || action.label}
              onClick={() => void handleRunAction(action)}
            >
              {busyAction === `action-${action.id}` ? (
                <LoaderCircle className="size-3.5 animate-spin" />
              ) : null}
              {action.label}
            </button>
          ))}
          {active && (
            <button
              type="button"
              className="lx-task-btn lx-task-btn-danger"
              disabled={busyAction !== null}
              onClick={() => void handleCancel()}
            >
              {busyAction === 'cancel' ? (
                <LoaderCircle className="size-3.5 animate-spin" />
              ) : (
                <Square className="size-3" />
              )}
              取消任务
            </button>
          )}
          {(artifacts.length > 0 || run.output_dir) && (
            <button
              type="button"
              className="lx-task-btn"
              disabled={busyAction !== null}
              onClick={() => void handleOpenOutput()}
            >
              {busyAction === 'output' ? (
                <LoaderCircle className="size-3.5 animate-spin" />
              ) : (
                <FolderOpen className="size-3.5" />
              )}
              打开产物目录
            </button>
          )}
          <button type="button" className="lx-task-btn" onClick={onClose}>
            <X className="size-3.5" />
            关闭此任务
          </button>
        </div>
      </div>
      <div className="lx-task-body">
        {succeeded && downloadAction && (
          <div className="mb-3 flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2.5 text-xs leading-5 text-emerald-800">
            <Download className="mt-0.5 size-3.5 shrink-0" />
            <span>
              导出中心报告已生成。点右上角「{downloadAction.label}
              」按清单补下载到本地;还有未生成的条目时,过几分钟可以回来继续下载。
            </span>
          </div>
        )}
        <div className="lx-task-stage">
          <span className="flex items-center gap-1.5">
            {active && <LoaderCircle className="size-3.5 animate-spin text-brand" />}
            {label}
          </span>
          <span className="lx-task-percent">
            {percent === null ? (indeterminate ? '处理中' : '—') : `${Math.round(percent)}%`}
          </span>
        </div>
        <div
          role="progressbar"
          aria-label="导出任务进度"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={percent === null ? undefined : Math.round(percent)}
          className="h-1.5 overflow-hidden rounded-full bg-[#e9f0fb]"
        >
          <div
            className="h-full rounded-full bg-brand transition-[width] duration-300"
            style={{ width: `${percent ?? (indeterminate ? 38 : 0)}%` }}
          />
        </div>
        {stages.length > 0 && (
          <div className="lx-stage-track mt-3">
            {stages.map((stage) => {
              const tone = stageTone(stage.status)
              return (
                <span key={stage.id} className="lx-stage-pill" data-state={tone}>
                  {tone === 'succeeded' ? (
                    <CircleCheck className="size-3" />
                  ) : tone === 'running' ? (
                    <LoaderCircle className="size-3 animate-spin" />
                  ) : tone === 'failed' ? (
                    <CircleAlert className="size-3" />
                  ) : (
                    <CircleDot className="size-3 opacity-60" />
                  )}
                  {stage.label || stage.id}
                  <span className="opacity-70">· {stageStatusLabel(stage.status)}</span>
                </span>
              )
            })}
          </div>
        )}
        {errorText && (
          <div className="mt-3 rounded-xl border border-danger/25 bg-danger-soft px-3 py-2.5 text-xs text-danger">
            <div className="flex items-start gap-2">
              <CircleAlert className="mt-0.5 size-3.5 shrink-0" />
              <div className="min-w-0 flex-1">
                <div className="font-semibold">{errorText}</div>
                {errorDetail && (
                  <details className="mt-1">
                    <summary className="cursor-pointer">错误详情</summary>
                    <pre className="mono mt-1 max-h-40 overflow-auto whitespace-pre-wrap break-words">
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
            className={cn('lx-task-feedback', feedback.tone === 'danger' && 'text-danger')}
            role={feedback.tone === 'danger' ? 'alert' : 'status'}
          >
            {feedback.text}
          </p>
        )}
        {logs.length > 0 && (
          <div className="lx-console">
            <div className="lx-console-head">
              <span className="lx-console-dots">
                <span />
                <span />
                <span />
              </span>
              <span>实时日志 · {logs.length} 条</span>
            </div>
            <div className="lx-console-body">
              {logs.map((log, index) => (
                <div key={`${log.seq ?? 'log'}-${index}`}>
                  <span className="lx-log-time">{formatLogTime(log, index)}</span>
                  <span
                    className={cn(
                      log.level === 'error' && 'text-red-300',
                      (log.level === 'warn' || log.level === 'warning') && 'text-amber-300',
                      log.level === 'success' && 'text-emerald-300',
                    )}
                  >
                    {log.text}
                  </span>
                </div>
              ))}
              <div ref={logEndRef} />
            </div>
          </div>
        )}
        {artifacts.length > 0 && (
          <div className="lx-task-artifacts">
            {artifacts.map((artifact, index) => {
              const id = artifactId(artifact)
              const sheets = artifactSheets(artifact)
              return (
                <div className="lx-artifact-row" key={id || `${artifact.filename}-${index}`}>
                  <FileSpreadsheet className="size-4 shrink-0 text-brand" />
                  <div className="min-w-0 flex-1">
                    <div className="lx-artifact-name" title={artifactTitle(artifact)}>
                      {artifactTitle(artifact)}
                    </div>
                    <div className="lx-artifact-meta">
                      {fmtBytes(artifact.size_bytes)}
                      {artifact.complete === false && ' · 正在生成'}
                      {sheets.length > 0 && ` · 工作表:${sheets.join(' / ')}`}
                    </div>
                  </div>
                  <button
                    type="button"
                    className="lx-text-btn"
                    disabled={!id || busyAction !== null}
                    onClick={() => void handleArtifact(artifact, 'open')}
                  >
                    {busyAction === `artifact-${id}-open` ? (
                      <LoaderCircle className="size-3 animate-spin" />
                    ) : (
                      <Eye className="size-3" />
                    )}
                    打开
                  </button>
                  <button
                    type="button"
                    className="lx-text-btn"
                    disabled={!id || busyAction !== null}
                    onClick={() => void handleArtifact(artifact, 'reveal')}
                  >
                    {busyAction === `artifact-${id}-reveal` ? (
                      <LoaderCircle className="size-3 animate-spin" />
                    ) : (
                      <FolderOpen className="size-3" />
                    )}
                    定位
                  </button>
                </div>
              )
            })}
          </div>
        )}
        {(run.output_dir ||
          warnings.length > 0 ||
          (run.summary !== undefined && run.summary !== null)) && (
          <details className="lx-task-more">
            <summary>运行详情{terminalStatus(run.status) ? '' : '(运行中)'}</summary>
            {run.output_dir && (
              <div className="lx-task-detail-row">
                <span className="text-ink-3">输出目录:</span>
                <span className="mono break-all">{run.output_dir}</span>
              </div>
            )}
            {warnings.length > 0 && (
              <div className="lx-task-detail-row">
                <div className="font-medium text-warn">警告({warnings.length})</div>
                <ul className="mt-1 list-disc space-y-1 pl-4">
                  {warnings.map((warning, index) => (
                    <li key={index} className="break-words">
                      {unknownText(warning)}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {run.summary !== undefined && run.summary !== null && (
              <pre className="mono mt-2 max-h-48 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-white p-2 text-2xs">
                {unknownText(run.summary)}
              </pre>
            )}
          </details>
        )}
      </div>
    </section>
  )
}
