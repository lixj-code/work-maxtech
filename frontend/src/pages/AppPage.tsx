import { useMemo, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { Link, useParams, useSearchParams } from 'react-router'
import {
  ArrowLeft,
  BookOpen,
  Check,
  ChevronRight,
  CircleAlert,
  CircleCheck,
  FolderOpen,
  LoaderCircle,
  Play,
  RefreshCw,
  SearchX,
  X,
} from 'lucide-react'

import { openWorkspace, preflight, startRun } from '@/api'
import type {
  AppSpec,
  InputScan,
  InputScanFile,
  Preflight,
  PreflightCheck,
  Run,
  SlotSpec,
} from '@/api/types'
import { DownloadTemplate } from '@/components/DownloadTemplate'
import { LingxingDownloadWorkbench } from '@/components/lingxing/LingxingDownloadWorkbench'
import { HintBadge } from '@/components/HintBadge'
import { MarkdownView } from '@/components/MarkdownView'
import { MockBadge } from '@/components/MockBadge'
import { RunPanel } from '@/components/RunPanel'
import { SlotField } from '@/components/SlotField'
import { Button } from '@/components/ui/button'
import relationTableUsage from '@/content/relation_table-usage.md?raw'
import { useApp, useDoc, useInputScan, useRunStream } from '@/hooks/queries'
import { fmtBytes, fmtDur, shortPath } from '@/lib/format'
import {
  buildInitialInputs,
  normalizeInputs,
  stringValue,
  validateSlots,
  type SlotErrors,
  type SlotValues,
} from '@/lib/slots'

type BusyAction = 'preflight' | 'start' | null

/** 数据源分类色板（集中一处管理，低饱和且与 ok / warn / danger 状态色区分）。 */
const SOURCE_CATEGORY_COLORS = {
  blue: 'border-[#c9e0fb] bg-[#eaf2fd] text-[#0062c4]',
  violet: 'border-[#e5d6f5] bg-[#f4ecfb] text-[#6b3fa0]',
  green: 'border-[#cfe3d5] bg-[#ebf5ed] text-[#2f6b45]',
  amber: 'border-[#f2ddc6] bg-[#fdf3e8] text-[#93571c]',
  slate: 'border-[#d5d9e3] bg-[#eef0f5] text-[#4a5266]',
} as const

/** 已知分类集中配色，同页不同分类不撞色；未知分类按名称稳定哈希兜底。 */
const SOURCE_CATEGORY_COLOR_MAP: Record<string, keyof typeof SOURCE_CATEGORY_COLORS> = {
  关系表: 'blue',
  销售表现: 'violet',
  产品表现: 'green',
  其他匹配文件: 'slate',
}

const SOURCE_CATEGORY_COLOR_KEYS = Object.keys(SOURCE_CATEGORY_COLORS) as Array<
  keyof typeof SOURCE_CATEGORY_COLORS
>

/** 按应用 + 来源分类集中配置展示名，避免影响其他页面的同名/近似来源。 */
const SOURCE_CATEGORY_LABELS: Record<string, Record<string, string>> = {
  sales_comparison_jijia: { 销售表现: '销售表现-MSKU' },
}

function sourceCategoryLabel(appId: string, category: string): string {
  return SOURCE_CATEGORY_LABELS[appId]?.[category] ?? category
}

function sourceBadgeClass(category: string): string {
  const known = SOURCE_CATEGORY_COLOR_MAP[category]
  if (known) return SOURCE_CATEGORY_COLORS[known]
  let hash = 0
  for (const char of category) hash = (hash * 31 + char.codePointAt(0)!) | 0
  return SOURCE_CATEGORY_COLORS[
    SOURCE_CATEGORY_COLOR_KEYS[Math.abs(hash) % SOURCE_CATEGORY_COLOR_KEYS.length]
  ]
}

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

/** 处理阶段流程图：序号节点 + 箭头连接，展示阶段名称与权重百分比。 */
function StageFlow({ stages }: { stages: AppSpec['stages'] }) {
  return (
    <ol className="mt-3 flex flex-wrap items-center gap-x-2 gap-y-2">
      {stages.map((stage, index) => (
        <li key={stage.id} className="flex items-center gap-2">
          <div
            title={`${index + 1}. ${stage.label}（${stage.weight}%）`}
            className="flex items-center gap-2 rounded-lg border border-hairline bg-white px-3 py-2"
          >
            <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-brand-soft text-2xs font-semibold text-brand tabular-nums">
              {index + 1}
            </span>
            <span className="text-2xs font-medium whitespace-nowrap text-ink-2">{stage.label}</span>
            <span className="rounded-md bg-canvas px-1.5 py-0.5 text-2xs font-semibold whitespace-nowrap text-ink-2 tabular-nums">
              {stage.weight}%
            </span>
          </div>
          {index < stages.length - 1 && (
            <ChevronRight
              className="size-4 shrink-0 text-line"
              strokeWidth={1.75}
              aria-hidden="true"
            />
          )}
        </li>
      ))}
    </ol>
  )
}

/** 本地扫描文件按数据源分类分组：已声明的来源即使没匹配到文件也保留一组，用于展示未找到状态。 */
function buildScanTableGroups(scan: InputScan) {
  const fileByName = new Map<string, InputScanFile>()
  for (const file of scan.files) fileByName.set(file.name, file)

  const groups = new Map<string, ScanTableGroup>()
  const ensureGroup = (category: string): ScanTableGroup => {
    let group = groups.get(category)
    if (!group) {
      group = { category, rows: [] }
      groups.set(category, group)
    }
    return group
  }

  for (const source of scan.sources) {
    const group = ensureGroup(source.name)
    const files = source.files.map(
      (name) =>
        fileByName.get(name) ?? {
          name,
          path: '',
          size_bytes: null,
          modified_at: null,
          sources: [source.name],
        },
    )
    if (files.length > 0) group.rows.push(...files.map((file) => ({ file })))
  }

  // 兜底：未归入任何声明来源的匹配文件按 file.sources 分组展示
  const categorized = new Set<string>()
  for (const group of groups.values()) {
    for (const row of group.rows) {
      if (row.file) categorized.add(row.file.name)
    }
  }
  for (const file of scan.files) {
    if (categorized.has(file.name)) continue
    const group = ensureGroup(file.sources[0] ?? '其他匹配文件')
    group.rows.push({ file })
  }

  for (const group of groups.values()) {
    if (group.rows.length === 0) group.rows.push({ file: null })
  }

  return [...groups.values()]
}

interface ScanTableGroup {
  category: string
  rows: { file: InputScanFile | null }[]
}

function AppPageSkeleton() {
  return (
    <div className="space-y-5" aria-label="正在加载应用信息">
      <div className="surface-card animate-pulse p-5">
        <div className="h-6 w-48 rounded-lg bg-canvas" />
        <div className="mt-3 h-4 w-80 max-w-full rounded-lg bg-canvas" />
      </div>
      <div className="surface-card animate-pulse p-5">
        <div className="h-5 w-32 rounded-lg bg-canvas" />
        <div className="mt-4 space-y-3">
          {[0, 1, 2, 3, 4].map((row) => (
            <div key={row} className="h-10 rounded-lg bg-canvas" />
          ))}
        </div>
      </div>
      <div className="surface-card animate-pulse p-5">
        <div className="h-5 w-28 rounded-lg bg-canvas" />
        <div className="mt-4 h-4 w-3/4 rounded-lg bg-canvas" />
        <div className="mt-2 h-4 w-1/2 rounded-lg bg-canvas" />
      </div>
      <div className="surface-card animate-pulse p-5">
        <div className="h-5 w-28 rounded-lg bg-canvas" />
        <div className="mt-4 h-4 w-2/3 rounded-lg bg-canvas" />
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
      <h1 className="mt-4 text-[26px] leading-tight font-semibold tracking-[-0.02em]">
        无法打开应用
      </h1>
      <p className="mt-2 text-sm text-ink-3">
        请确认应用 ID 是否正确或后端服务是否可用，也可从左侧选择一个应用。
      </p>
      <details className="mt-2 text-2xs text-ink-3">
        <summary className="cursor-pointer">技术详情</summary>
        {id && <p className="mono mt-1 break-all">应用 ID：{id}</p>}
        <p className="mono mt-1 break-all">{message}</p>
      </details>
      <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
        <Button variant="outline" onClick={onRetry}>
          <RefreshCw />
          重试
        </Button>
        <Button asChild>
          <Link to="/apps/relation_table">
            <ArrowLeft />
            前往关系表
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

function DocsPanel({
  app,
  collapsible = false,
  contentHeightClass = 'h-80',
}: {
  app: AppSpec
  collapsible?: boolean
  /** 折叠布局下文档滚动区的高度上限类，默认 h-80 */
  contentHeightClass?: string
}) {
  const docQuery = useDoc(app.id)
  const [open, setOpen] = useState(true)
  const guideUrl =
    app.docs.guide_url && /^https?:\/\//i.test(app.docs.guide_url) ? app.docs.guide_url : ''
  const expanded = !collapsible || open

  const title = (
    <div className="flex items-center gap-2">
      {collapsible && (
        <ChevronRight
          className={`size-4 text-ink-3 transition-transform ${open ? 'rotate-90' : ''}`}
          aria-hidden="true"
        />
      )}
      <BookOpen className="size-4 text-brand" />
      <h2 className="text-base font-semibold">说明文档</h2>
    </div>
  )

  return (
    <section className="surface-card overflow-hidden">
      <div
        className={`flex items-center justify-between gap-3 px-4 py-3 ${
          expanded ? 'border-b border-hairline' : ''
        }`}
      >
        {collapsible ? (
          <button
            type="button"
            aria-expanded={open}
            onClick={() => setOpen((value) => !value)}
            className="-mx-1 flex items-center rounded-lg px-1 py-0.5 text-left transition-colors hover:bg-canvas/60 focus-visible:ring-2 focus-visible:ring-brand/30 focus-visible:outline-none"
          >
            {title}
          </button>
        ) : (
          title
        )}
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
      {expanded && (
        <div className={collapsible ? `${contentHeightClass} overflow-y-auto p-4` : 'p-4'}>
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
        </div>
      )}
    </section>
  )
}

interface LocalScanPanelProps {
  appId: string
  scan: InputScan | undefined
  isPending: boolean
  isError: boolean
  errorMessage: string
  isFetching: boolean
  disabled: boolean
  openingDir: boolean
  matchedCount: number
  onRescan: () => void
  onOpen: () => void
  /** plain：数据处理统一布局使用，去掉外层卡片边框与头部按钮，文件列表改用表格展示 */
  variant?: 'card' | 'plain'
  /** plain 变体下文件表格的高度上限类，默认 max-h-64 */
  tableMaxHeightClass?: string
}

/** 通用应用页的本地工作目录扫描块：显示目录状态与检测到的文件数，可回填到主输入槽。 */
function LocalScanPanel({
  appId,
  scan,
  isPending,
  isError,
  errorMessage,
  isFetching,
  disabled,
  openingDir,
  matchedCount,
  onRescan,
  onOpen,
  variant = 'card',
  tableMaxHeightClass = 'max-h-64',
}: LocalScanPanelProps) {
  const plain = variant === 'plain'
  // plain 变体放在卡片 p-4 内，自身不再叠加 mt-3，避免上方留白偏大
  const topGap = plain ? '' : 'mt-3'
  const scanGroups = plain && scan && scan.exists ? buildScanTableGroups(scan) : []
  return (
    <div className={plain ? undefined : 'rounded-xl border border-hairline bg-canvas/40 p-3.5'}>
      {!plain && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <FolderOpen className="size-4 shrink-0 text-brand" />
            <h3 className="text-sm font-medium">本地工作目录</h3>
            {scan && (
              <span
                className={
                  scan.exists
                    ? 'rounded-full bg-ok-soft px-2 py-0.5 text-2xs text-ok'
                    : 'rounded-full bg-warn-soft px-2 py-0.5 text-2xs text-warn'
                }
              >
                {scan.exists ? '目录正常' : '目录不存在'}
              </span>
            )}
            {!scan && isPending && <span className="text-xs text-ink-3">正在读取工作目录…</span>}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={disabled}
              onClick={onRescan}
            >
              {isFetching ? <LoaderCircle className="animate-spin" /> : <RefreshCw />}
              {isFetching ? '正在扫描…' : '重新扫描'}
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={disabled || openingDir || !scan?.exists}
              onClick={onOpen}
            >
              {openingDir ? <LoaderCircle className="animate-spin" /> : <FolderOpen />}
              {openingDir ? '正在打开…' : '打开输入目录'}
            </Button>
          </div>
        </div>
      )}

      {isError && !scan && (
        <div
          role="alert"
          className={`${topGap} flex flex-wrap items-center justify-between gap-2 rounded-lg border border-danger/20 bg-danger-soft/50 px-3 py-2 text-xs text-danger`}
        >
          <span>{errorMessage}</span>
          <Button type="button" size="xs" variant="outline" disabled={disabled} onClick={onRescan}>
            <RefreshCw />
            重试
          </Button>
        </div>
      )}

      {!scan && isPending && (
        <div className={`${topGap} flex items-center gap-2 text-xs text-ink-3`}>
          <LoaderCircle className="size-3.5 animate-spin" />
          正在扫描本地目录…
        </div>
      )}

      {scan && !scan.exists && (
        <div
          className={`${topGap} rounded-lg border border-warn/25 bg-warn-soft/60 px-3 py-2 text-xs leading-5 text-ink-2`}
        >
          <p>
            目录不存在：<span className="mono">{shortPath(scan.path, 2)}</span>
            。请确认设置页的工作目录，或直接在下方填写路径、上传文件。
          </p>
          <Link
            to="/settings"
            className="mt-1 inline-flex text-xs font-medium text-brand hover:underline"
          >
            去设置页配置工作目录
          </Link>
        </div>
      )}

      {scan && scan.exists && matchedCount === 0 && (
        <p
          className={`${topGap} rounded-lg border border-hairline bg-white px-3 py-2 text-xs leading-5 text-ink-3`}
        >
          目录里暂未检测到匹配文件（按应用声明的文件名规则匹配）。放入文件后点「重新扫描」，或直接在下方填写路径、上传文件。
        </p>
      )}

      {scan && scan.exists && matchedCount > 0 && plain && (
        <div className={`${topGap} overflow-hidden rounded-lg border border-hairline bg-white`}>
          <div className={`${tableMaxHeightClass} overflow-auto`}>
            <table className="w-full table-fixed border-collapse text-left text-xs">
              <colgroup>
                <col className="w-[140px]" />
                <col />
                <col className="w-[12%]" />
                <col className="w-[88px]" />
              </colgroup>
              <thead className="sticky top-0 bg-canvas/90 text-2xs font-medium text-ink-3 backdrop-blur">
                <tr className="border-b border-hairline">
                  <th scope="col" className="px-3 py-2 font-medium">
                    数据源分类
                  </th>
                  <th scope="col" className="px-3 py-2 font-medium">
                    文件名
                  </th>
                  <th scope="col" className="px-3 py-2 text-right font-medium">
                    大小
                  </th>
                  <th scope="col" className="px-3 py-2 text-center font-medium">
                    状态检查
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-hairline">
                {scanGroups.map((group) =>
                  group.rows.map((row, rowIndex) => (
                    <tr
                      key={`${group.category}-${row.file?.path || row.file?.name || 'missing'}`}
                      className="hover:bg-canvas/40"
                    >
                      {rowIndex === 0 && (
                        <td
                          rowSpan={group.rows.length}
                          className={`border-r border-hairline px-3 py-2.5 ${
                            group.rows.length > 1 ? 'align-top' : 'align-middle'
                          }`}
                        >
                          <span
                            title={sourceCategoryLabel(appId, group.category)}
                            className={`inline-flex max-w-full items-center truncate rounded-full px-2 py-0.5 text-2xs leading-4 font-medium ${sourceBadgeClass(group.category)}`}
                          >
                            {sourceCategoryLabel(appId, group.category)}
                          </span>
                        </td>
                      )}
                      <td className="px-3 py-2.5 align-middle">
                        {row.file ? (
                          <div
                            className="truncate leading-5 font-medium text-ink-2"
                            title={row.file.path || row.file.name}
                          >
                            {row.file.name}
                          </div>
                        ) : (
                          <div className="flex h-5 items-center text-2xs text-ink-3">
                            未找到匹配文件
                          </div>
                        )}
                      </td>
                      <td className="mono px-3 py-2.5 text-right align-middle text-2xs leading-5 whitespace-nowrap text-ink-3 tabular-nums">
                        {row.file ? fmtBytes(row.file.size_bytes) : '—'}
                      </td>
                      <td className="px-3 py-2.5 text-center align-middle">
                        {row.file ? (
                          <span
                            title="已找到匹配文件"
                            aria-label="已找到匹配文件"
                            className="inline-flex h-5 w-5 items-center justify-center text-ok/70"
                          >
                            <Check className="size-3.5" aria-hidden="true" />
                          </span>
                        ) : (
                          <span
                            title="未找到匹配文件"
                            aria-label="未找到匹配文件"
                            className="inline-flex h-5 w-5 items-center justify-center text-danger"
                          >
                            <X className="size-3.5" aria-hidden="true" />
                          </span>
                        )}
                      </td>
                    </tr>
                  )),
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {scan && scan.exists && matchedCount > 0 && !plain && (
        <div className="mt-3 overflow-hidden rounded-lg border border-hairline bg-white">
          <div className="border-b border-hairline px-3 py-2.5">
            <span className="inline-flex size-6 items-center justify-center rounded-full bg-brand-soft text-2xs font-semibold text-brand tabular-nums">
              {matchedCount}
            </span>
          </div>
          <ul className="max-h-60 divide-y divide-hairline overflow-auto text-xs">
            {scan.files.map((file) => (
              <li
                key={file.path || file.name}
                className="flex items-center justify-between gap-3 px-3 py-2"
              >
                <span className="min-w-0 truncate text-ink-2" title={file.path || file.name}>
                  {file.name}
                </span>
                <span className="shrink-0 text-2xs text-ink-3">{fmtBytes(file.size_bytes)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

function AppWorkspace({ app }: { app: AppSpec }) {
  const queryClient = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const isDownloadTemplate = app.template === 'download'
  // 第四轮设计反馈仅针对关系表页：隐藏页头提示与副标题、放大说明区高度
  const isRelationTable = app.id === 'relation_table'
  // 设计反馈：奥特莱推荐页不显示页头「预检与处理说明」问号提示
  const hidePreflightHint = isRelationTable || app.id === 'outlet_recommendation'
  const [inputs, setInputs] = useState<SlotValues>(() => buildInitialInputs(app.slots))
  const [errors, setErrors] = useState<SlotErrors>({})
  const [preflightResult, setPreflightResult] = useState<Preflight | null>(null)
  const [detailsOpen, setDetailsOpen] = useState(true)
  const [busy, setBusy] = useState<BusyAction>(null)
  const [actionError, setActionError] = useState('')
  const [openingDir, setOpeningDir] = useState(false)
  const [primarySlotTouched, setPrimarySlotTouched] = useState(false)

  const runId = searchParams.get('run_id')
  const runQuery = useRunStream(runId)
  const scanQuery = useInputScan(app.id)
  const scan = scanQuery.data

  // 主输入槽（folder）用于把扫描到的本地目录回填进输入表
  const primaryFolderSlot = useMemo(() => {
    const slot = app.slots.find((item) => item.id === app.primary_slot)
    return slot && slot.kind === 'folder' ? slot : undefined
  }, [app])
  const showLocalScan = Boolean(app.input_folder || app.data_sources.length > 0)

  const showDetails = Boolean(
    app.description || app.stages.length > 0 || app.run_actions.length > 0,
  )
  const activeBusy = busy !== null
  const actionsDisabled = activeBusy

  const handleRescan = () => {
    setActionError('')
    setPreflightResult(null)
    void scanQuery.refetch()
  }

  const handleOpenInputDir = async () => {
    if (!scan?.path) return
    setActionError('')
    setOpeningDir(true)
    try {
      await openWorkspace(scan.path)
    } catch (error) {
      setActionError(messageOf(error, '打开输入目录失败，请手动访问该目录。'))
    } finally {
      setOpeningDir(false)
    }
  }

  // 通用应用页：扫描到匹配文件时，主输入槽为空就自动回填本地工作目录（派生值，不依赖副作用）
  const autoPrimaryPath = useMemo(() => {
    if (!showLocalScan || !primaryFolderSlot) return ''
    if (!scan?.exists || scan.files.length === 0) return ''
    return scan.path
  }, [showLocalScan, primaryFolderSlot, scan])

  const effectiveInputs = useMemo<SlotValues>(() => {
    if (!autoPrimaryPath || !primaryFolderSlot || primarySlotTouched) return inputs
    const slotId = primaryFolderSlot.id
    if (stringValue(inputs[slotId]).trim()) return inputs
    return { ...inputs, [slotId]: autoPrimaryPath }
  }, [autoPrimaryPath, primaryFolderSlot, primarySlotTouched, inputs])

  // 自动回填是否实际生效（与 effectiveInputs 的判定保持一致），生效时隐藏主输入槽输入块
  const autoFilledPrimary = Boolean(
    autoPrimaryPath &&
    primaryFolderSlot &&
    !primarySlotTouched &&
    !stringValue(inputs[primaryFolderSlot.id]).trim(),
  )
  const visibleGenericSlots = autoFilledPrimary
    ? app.slots.filter((slot) => slot.id !== primaryFolderSlot?.id)
    : app.slots

  const updateSlot = (slot: SlotSpec, value: unknown) => {
    if (primaryFolderSlot && slot.id === primaryFolderSlot.id) setPrimarySlotTouched(true)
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
    const nextErrors = validateSlots(app.slots, effectiveInputs)
    setErrors(nextErrors)
    if (Object.keys(nextErrors).length > 0) {
      setPreflightResult(null)
      setActionError('请先补全或修正标出的输入项。')
      return null
    }
    return normalizeInputs(app.slots, effectiveInputs)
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

  const handleActionRun = (run: Run) => {
    const next = new URLSearchParams(searchParams)
    next.set('run_id', run.run_id)
    setSearchParams(next)
    void queryClient.invalidateQueries({ queryKey: ['runs'] })
  }

  const preflightHint = (
    <HintBadge
      label="预检与处理说明"
      content="开始处理会先执行预检；通过后立即创建任务，并在下方实时显示进度与日志。"
    />
  )

  const detailsContent = (
    <div className="space-y-3 text-xs leading-5 text-ink-3">
      {isRelationTable ? (
        <MarkdownView markdown={relationTableUsage} />
      ) : (
        app.description && <p className="whitespace-pre-line">{app.description}</p>
      )}
      {app.stages.length > 0 && (
        <div>
          <div className="font-medium text-ink-2">处理阶段</div>
          <StageFlow stages={app.stages} />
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
  )

  const detailsPanel = showDetails ? (
    <section className="surface-card overflow-hidden">
      <div
        className={`flex items-center justify-between gap-3 px-4 py-3 ${
          detailsOpen ? 'border-b border-hairline' : ''
        }`}
      >
        <button
          type="button"
          aria-expanded={detailsOpen}
          onClick={() => setDetailsOpen((value) => !value)}
          className="-mx-1 flex items-center rounded-lg px-1 py-0.5 text-left transition-colors hover:bg-canvas/60 focus-visible:ring-2 focus-visible:ring-brand/30 focus-visible:outline-none"
        >
          <div className="flex items-center gap-2">
            <ChevronRight
              className={`size-4 text-ink-3 transition-transform ${detailsOpen ? 'rotate-90' : ''}`}
              aria-hidden="true"
            />
            <BookOpen className="size-4 text-brand" />
            <h2 className="text-base font-semibold">使用说明</h2>
          </div>
        </button>
      </div>
      {detailsOpen && <div className="p-4">{detailsContent}</div>}
    </section>
  ) : null

  return (
    <div className="space-y-5">
      <section className="surface-card flex flex-wrap items-center justify-between gap-4 px-5 py-4">
        <div className="flex min-w-0 flex-1 items-center gap-2">
          <h1 className="text-[26px] leading-tight font-semibold tracking-[-0.02em]">{app.name}</h1>
          <MockBadge />
        </div>
        <div className="flex flex-wrap items-center justify-end gap-2">
          {!hidePreflightHint && preflightHint}
          <Button
            variant="outline"
            disabled={actionsDisabled}
            onClick={() => void handlePreflight()}
          >
            {busy === 'preflight' ? <LoaderCircle className="animate-spin" /> : <CircleCheck />}
            仅预检
          </Button>
          <Button disabled={actionsDisabled} onClick={() => void handleStart()}>
            {busy === 'start' ? <LoaderCircle className="animate-spin" /> : <Play />}
            {busy === 'start' ? '正在启动…' : isDownloadTemplate ? '创建导出任务' : '开始处理'}
          </Button>
        </div>
      </section>

      <div className="min-w-0 space-y-5">
        {isDownloadTemplate ? (
          <DownloadTemplate
            app={app}
            inputs={inputs}
            errors={errors}
            onChange={(slotId, value) => updateSlot({ id: slotId } as SlotSpec, value)}
            onError={(slotId, message) => {
              setErrors((current) => {
                const next = { ...current }
                if (message) next[slotId] = message
                else delete next[slotId]
                return next
              })
              setPreflightResult(null)
            }}
          />
        ) : (
          <section className="surface-card overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-hairline px-4 py-3">
              <div className="flex items-center gap-2">
                <h2 className="text-base font-semibold">数据准备</h2>
                {showLocalScan && scan?.exists && scan.files.length > 0 && (
                  <span className="inline-flex size-6 items-center justify-center rounded-full bg-brand-soft text-2xs font-semibold text-brand tabular-nums">
                    {scan.files.length}
                  </span>
                )}
              </div>
              {showLocalScan && (
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={activeBusy}
                    onClick={handleRescan}
                  >
                    {scanQuery.isFetching ? (
                      <LoaderCircle className="animate-spin" />
                    ) : (
                      <RefreshCw />
                    )}
                    {scanQuery.isFetching ? '正在扫描…' : '重新扫描'}
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={activeBusy || openingDir || !scan?.exists}
                    onClick={() => void handleOpenInputDir()}
                  >
                    {openingDir ? <LoaderCircle className="animate-spin" /> : <FolderOpen />}
                    {openingDir ? '正在打开…' : '打开输入目录'}
                  </Button>
                </div>
              )}
            </div>
            {actionError && (
              <div className="space-y-3 border-b border-hairline px-4 py-3">
                {actionError && (
                  <div
                    role="alert"
                    className="flex items-start gap-2 rounded-xl border border-danger/20 bg-danger-soft/50 px-3 py-2 text-sm text-danger"
                  >
                    <CircleAlert className="mt-0.5 size-4 shrink-0" />
                    <span>{actionError}</span>
                  </div>
                )}
              </div>
            )}
            <>
              {showLocalScan && (
                <div className="p-4">
                  <LocalScanPanel
                    appId={app.id}
                    scan={scan}
                    isPending={scanQuery.isPending}
                    isError={scanQuery.isError}
                    errorMessage={messageOf(scanQuery.error, '本地目录扫描失败')}
                    isFetching={scanQuery.isFetching}
                    disabled={activeBusy}
                    openingDir={openingDir}
                    matchedCount={scan?.files.length ?? 0}
                    onRescan={handleRescan}
                    onOpen={() => void handleOpenInputDir()}
                    variant="plain"
                    tableMaxHeightClass={isRelationTable ? 'max-h-[32rem]' : undefined}
                  />
                </div>
              )}
              {preflightResult && (
                <div className="border-t border-hairline px-4 py-3">
                  <PreflightResult result={preflightResult} />
                </div>
              )}
              {visibleGenericSlots.length > 0 ? (
                <div className="divide-y divide-hairline border-t border-hairline">
                  {visibleGenericSlots.map((slot) => (
                    <div key={`${app.id}:${slot.id}`} className="p-4">
                      <SlotField
                        appId={app.id}
                        slot={slot}
                        value={effectiveInputs[slot.id]}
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
              ) : app.slots.length === 0 ? (
                <p className="p-5 text-sm text-ink-3">该应用没有输入项，可直接处理。</p>
              ) : null}
            </>
          </section>
        )}

        {isDownloadTemplate && (
          <section className="surface-card p-4 sm:p-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="text-2xs font-semibold tracking-[0.12em] text-ink-3 uppercase">
                  03 / 建任务
                </div>
                <div className="mt-0.5 flex items-center gap-1.5">
                  <h2 className="text-base font-semibold">预检并建导出任务</h2>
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
                  {busy === 'start' ? '正在启动…' : '创建导出任务'}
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
            {!preflightResult && !actionError && (
              <p className="mt-3 text-xs leading-5 text-ink-3">
                默认「只建任务」：建完拿到编号后，在下方任务卡片点「下载」补下载报告。
              </p>
            )}
          </section>
        )}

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
            {runQuery.data && <RunPanel run={runQuery.data} onActionRun={handleActionRun} />}
          </section>
        )}

        {detailsPanel}
        <DocsPanel
          app={app}
          collapsible
          contentHeightClass={isRelationTable ? 'max-h-[36rem]' : undefined}
        />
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

  if (appQuery.data.id === 'lingxing_download') {
    return <LingxingDownloadWorkbench app={appQuery.data} />
  }

  return <AppWorkspace app={appQuery.data} />
}

export default function AppPage() {
  const { id } = useParams<{ id: string }>()
  return <AppDetail key={id ?? 'missing'} id={id} />
}
