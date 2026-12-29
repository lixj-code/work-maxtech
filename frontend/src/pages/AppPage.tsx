import { useMemo, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { Link, useParams, useSearchParams } from 'react-router'
import {
  ArrowLeft,
  BookOpen,
  Check,
  ChevronRight,
  CircleAlert,
  CircleCheck,
  FileOutput,
  FileUp,
  FolderOpen,
  LoaderCircle,
  Play,
  RefreshCw,
  SearchX,
  X,
} from 'lucide-react'

import { deleteUpload, openWorkspace, preflight, startRun, uploadFiles } from '@/api'
import { useMockActive } from '@/api/source'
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
import { fmtBytes, fmtDur, fmtTime, shortPath } from '@/lib/format'
import {
  buildInitialInputs,
  matchesAccept,
  matchesPatterns,
  normalizeInputs,
  stringValue,
  validateSlots,
  type SlotErrors,
  type SlotValues,
} from '@/lib/slots'

type BusyAction = 'preflight' | 'start' | null

interface SalesSourceDef {
  key: string
  title: string
  needle: string
  patterns: string[]
}

const SALES_SOURCE_CANDIDATES: SalesSourceDef[] = [
  {
    key: 'jijia',
    title: '积加「销售表现」',
    needle: '销售表现',
    patterns: ['*销售表现*MSKU*.xlsx'],
  },
  {
    key: 'lingxing',
    title: '领星「产品表现」',
    needle: '产品表现',
    patterns: ['产品表现*MSKU*.xlsx'],
  },
]

function salesSourceDefs(app: AppSpec): SalesSourceDef[] {
  const defs = SALES_SOURCE_CANDIDATES.flatMap((candidate) => {
    const source = app.data_sources.find(
      (item) =>
        item.name.includes(candidate.needle) ||
        item.patterns.some((pattern) => pattern.includes(candidate.needle)),
    )
    if (!source) return []
    return [
      {
        ...candidate,
        patterns: source.patterns.length > 0 ? source.patterns : candidate.patterns,
      },
    ]
  })
  // 兜底（旧 mock 或缺少 data_sources 时）：保持两套来源都能被检测到
  return defs.length > 0 ? defs : SALES_SOURCE_CANDIDATES
}

function relationPatterns(app: AppSpec): string[] {
  const source = app.data_sources.find((item) => item.name.includes('关系表'))
  return source && source.patterns.length > 0 ? source.patterns : ['关系表-*.xlsx']
}

function detectSourceKeys(names: string[], defs: SalesSourceDef[]): string[] {
  return defs
    .filter((def) => names.some((name) => matchesPatterns(name, def.patterns)))
    .map((def) => def.key)
}

function localSourceFiles(scan: InputScan | undefined, def: SalesSourceDef): string[] {
  if (!scan || !scan.exists) return []
  const source = scan.sources.find(
    (item) =>
      item.name.includes(def.needle) ||
      item.patterns.some((pattern) => def.patterns.includes(pattern)),
  )
  if (source) return source.files
  return scan.files.map((file) => file.name).filter((name) => matchesPatterns(name, def.patterns))
}

function localRelationFiles(scan: InputScan | undefined, patterns: string[]): string[] {
  if (!scan || !scan.exists) return []
  const source = scan.sources.find((item) => item.name.includes('关系表'))
  if (source) return source.files
  return scan.files.map((file) => file.name).filter((name) => matchesPatterns(name, patterns))
}

function localDetectedKeys(scan: InputScan | undefined, defs: SalesSourceDef[]): string[] {
  return defs.filter((def) => localSourceFiles(scan, def).length > 0).map((def) => def.key)
}

function sourceTagLabel(name: string): string {
  if (name.includes('销售表现')) return '积加销售表现'
  if (name.includes('产品表现')) return '领星产品表现'
  return name
}

const SOURCE_BADGE_PALETTES = [
  'bg-sky-50 text-sky-700 ring-sky-600/20',
  'bg-amber-50 text-amber-700 ring-amber-600/25',
  'bg-indigo-50 text-indigo-700 ring-indigo-600/20',
  'bg-emerald-50 text-emerald-700 ring-emerald-600/20',
  'bg-violet-50 text-violet-700 ring-violet-600/20',
  'bg-rose-50 text-rose-700 ring-rose-600/20',
]

function sourceBadgeClass(name: string): string {
  if (name.includes('关系表')) return SOURCE_BADGE_PALETTES[3]
  if (name.includes('销售表现')) return SOURCE_BADGE_PALETTES[1]
  if (name.includes('产品表现')) return SOURCE_BADGE_PALETTES[2]
  let hash = 0
  for (let i = 0; i < name.length; i += 1) {
    hash = (hash * 31 + name.charCodeAt(i)) >>> 0
  }
  return SOURCE_BADGE_PALETTES[hash % SOURCE_BADGE_PALETTES.length]
}

type FileCheckTone = 'ok' | 'warn' | 'danger'

interface SalesFileCheckRow {
  file: InputScanFile
  checkItem: string
  sources: string[]
  statusLabel: string
  statusTone: FileCheckTone
  statusHint: string
}

/**
 * 按 input-scan 匹配结果与后端预检规则（relation_file / sales_files）归类检查项与检查状态：
 * - 关系表：要求恰好 1 份，多份预检报错，单份正常。
 * - 积加销售表现 / 领星产品表现：通常 4 个周期文件，4 个为正常，非 4 个为预检警告（周期数不符）。
 */
function buildSalesFileCheckRows(scan: InputScan | undefined): SalesFileCheckRow[] {
  if (!scan) return []
  const sourceRows = scan.sources
  const relationSource = sourceRows.find((item) => item.name.includes('关系表'))
  const relationFiles = relationSource ? relationSource.files : []

  return scan.files.map((file) => {
    const sources = file.sources.length > 0 ? file.sources : ['其他匹配文件']
    const primary = sources[0] ?? ''
    const primarySource = sourceRows.find((item) => item.name === primary)
    if (primary.includes('关系表')) {
      const total = primarySource ? primarySource.count : relationFiles.length || 1
      if (total > 1) {
        return {
          file,
          checkItem: '关系表检查（需 1 份）',
          sources,
          statusLabel: '异常',
          statusTone: 'danger',
          statusHint: `预检规则要求目录里恰好 1 份关系表，当前匹配 ${total} 份，多份会报错。`,
        }
      }
      return {
        file,
        checkItem: '关系表检查（需 1 份）',
        sources,
        statusLabel: '正常',
        statusTone: 'ok',
        statusHint: '已匹配唯一关系表。',
      }
    }
    const label = sourceTagLabel(primary)
    const count = primarySource?.count ?? 1
    if (count !== 4) {
      return {
        file,
        checkItem: `${label}周期检查`,
        sources,
        statusLabel: '周期数异常',
        statusTone: 'warn',
        statusHint: `预检提示：${label}通常需 4 个周期文件，当前匹配 ${count} 个；运行时要求恰好 4 个周期。`,
      }
    }
    return {
      file,
      checkItem: `${label}周期检查`,
      sources,
      statusLabel: '正常',
      statusTone: 'ok',
      statusHint: `已匹配 ${count} 个周期文件。`,
    }
  })
}

const FILE_STATUS_CLASS: Record<FileCheckTone, string> = {
  ok: 'bg-ok-soft text-ok',
  warn: 'bg-warn-soft text-warn',
  danger: 'bg-danger-soft text-danger',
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
    <ol className="mt-2 flex flex-wrap items-center gap-x-1 gap-y-2">
      {stages.map((stage, index) => (
        <li key={stage.id} className="flex items-center gap-x-1">
          <div
            title={`${index + 1}. ${stage.label}（${stage.weight}%）`}
            className="flex items-center gap-1.5 rounded-lg border border-hairline bg-white px-2.5 py-1.5 shadow-[0_1px_2px_rgba(0,0,0,0.03)]"
          >
            <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-brand-soft text-2xs font-semibold text-brand">
              {index + 1}
            </span>
            <span className="text-2xs font-medium whitespace-nowrap text-ink-2">{stage.label}</span>
            <span className="rounded-full bg-canvas px-1.5 py-0.5 text-2xs leading-none text-ink-3">
              {stage.weight}%
            </span>
          </div>
          {index < stages.length - 1 && (
            <ChevronRight className="size-4 shrink-0 text-line" aria-hidden="true" />
          )}
        </li>
      ))}
    </ol>
  )
}

interface ScanTableGroup {
  category: string
  rows: { file: InputScanFile | null }[]
}

/** 本地扫描文件按数据源分类分组：已声明的来源即使没匹配到文件也保留一组，用于展示未找到状态。 */
function buildScanTableGroups(scan: InputScan): ScanTableGroup[] {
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
      <h2 className="text-sm font-semibold">说明文档</h2>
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
                <col className="w-[20%]" />
                <col />
                <col className="w-[12%]" />
                <col className="w-[20%]" />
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
                  <th scope="col" className="px-3 py-2 font-medium">
                    修改时间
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
                          className="border-r border-hairline px-3 py-2 align-top"
                        >
                          <span
                            title={group.category}
                            className={`inline-flex max-w-full items-center truncate rounded-full px-2 py-0.5 text-2xs leading-4 font-medium ring-1 ring-inset ${sourceBadgeClass(group.category)}`}
                          >
                            {sourceTagLabel(group.category)}
                          </span>
                        </td>
                      )}
                      <td className="px-3 py-2">
                        {row.file ? (
                          <div
                            className="truncate font-medium text-ink-2"
                            title={row.file.path || row.file.name}
                          >
                            {row.file.name}
                          </div>
                        ) : (
                          <span className="text-2xs text-ink-3">未找到匹配文件</span>
                        )}
                      </td>
                      <td className="px-3 py-2 text-right whitespace-nowrap text-2xs text-ink-3">
                        {row.file ? fmtBytes(row.file.size_bytes) : '—'}
                      </td>
                      <td className="px-3 py-2 whitespace-nowrap text-2xs text-ink-3">
                        {row.file?.modified_at ? fmtTime(row.file.modified_at) : '—'}
                      </td>
                      <td className="px-3 py-2 text-center">
                        {row.file ? (
                          <span
                            title="已找到匹配文件"
                            aria-label="已找到匹配文件"
                            className="inline-flex size-5 items-center justify-center rounded-full bg-ok-soft text-ok"
                          >
                            <Check className="size-3.5" aria-hidden="true" />
                          </span>
                        ) : (
                          <span
                            title="未找到匹配文件"
                            aria-label="未找到匹配文件"
                            className="inline-flex size-5 items-center justify-center rounded-full bg-danger-soft text-danger"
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
            <span className="inline-flex items-baseline gap-1.5 rounded-lg bg-brand-soft px-2.5 py-1 text-brand">
              <span className="text-base leading-none font-semibold">{matchedCount}</span>
              <span className="text-2xs">个匹配文件</span>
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
  const mockActive = useMockActive()
  const [searchParams, setSearchParams] = useSearchParams()
  const isSalesComparison = app.id.startsWith('sales_comparison')
  const isDownloadTemplate = app.template === 'download'
  // 第四轮设计反馈仅针对关系表页：隐藏页头提示与副标题、放大说明区高度
  const isRelationTable = app.id === 'relation_table'
  // 「数据处理」分类统一采用单栏布局：数据准备 → 处理进度 → 使用说明 → 说明文档
  const isUnifiedLayout = app.category.trim() === '数据处理'
  const [inputs, setInputs] = useState<SlotValues>(() => {
    const initial = buildInitialInputs(app.slots)
    if (app.id.startsWith('sales_comparison')) {
      initial.input_dir = ''
    }
    return initial
  })
  const [errors, setErrors] = useState<SlotErrors>({})
  const [preflightResult, setPreflightResult] = useState<Preflight | null>(null)
  const [detailsOpen, setDetailsOpen] = useState(true)
  const [busy, setBusy] = useState<BusyAction>(null)
  const [uploading, setUploading] = useState(false)
  const [uploadedFiles, setUploadedFiles] = useState<string[]>([])
  const [preferUpload, setPreferUpload] = useState(false)
  const [actionError, setActionError] = useState('')
  const salesFileInputRef = useRef<HTMLInputElement>(null)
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

  const visibleSlots = isSalesComparison
    ? app.slots.filter((slot) => slot.id !== 'input_dir' && slot.id !== 'source')
    : app.slots
  const sourceDefs = useMemo(
    () => (isSalesComparison ? salesSourceDefs(app) : []),
    [app, isSalesComparison],
  )
  const relationPatternList = useMemo(() => relationPatterns(app), [app])
  const activeMode: 'local' | 'upload' = preferUpload ? 'upload' : 'local'
  const localKeys = localDetectedKeys(scan, sourceDefs)
  const hasLocalSalesFiles = localKeys.length > 0
  const matchedSourceFiles = (def: SalesSourceDef): string[] =>
    activeMode === 'local'
      ? localSourceFiles(scan, def)
      : uploadedFiles.filter((name) => matchesPatterns(name, def.patterns))
  const detectedKeys = sourceDefs
    .filter((def) => matchedSourceFiles(def).length > 0)
    .map((def) => def.key)
  const selectedSource = detectedKeys.includes(stringValue(inputs.source))
    ? stringValue(inputs.source)
    : (detectedKeys[0] ?? '')
  const activeRelationFiles =
    activeMode === 'local'
      ? localRelationFiles(scan, relationPatternList)
      : uploadedFiles.filter((name) => matchesPatterns(name, relationPatternList))
  const scanning = isSalesComparison && scanQuery.isFetching
  const showDetails = Boolean(
    app.description || app.stages.length > 0 || app.run_actions.length > 0,
  )
  const activeBusy = busy !== null
  const actionsDisabled = activeBusy || uploading || scanning
  const salesFileCheckRows = useMemo(() => buildSalesFileCheckRows(scan), [scan])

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
    if (isSalesComparison || !showLocalScan || !primaryFolderSlot) return ''
    if (!scan?.exists || scan.files.length === 0 || preferUpload) return ''
    return scan.path
  }, [isSalesComparison, showLocalScan, primaryFolderSlot, scan, preferUpload])

  const effectiveInputs = useMemo<SlotValues>(() => {
    if (!autoPrimaryPath || !primaryFolderSlot || primarySlotTouched) return inputs
    const slotId = primaryFolderSlot.id
    if (stringValue(inputs[slotId]).trim()) return inputs
    return { ...inputs, [slotId]: autoPrimaryPath }
  }, [autoPrimaryPath, primaryFolderSlot, primarySlotTouched, inputs])

  // 自动回填是否实际生效（与 effectiveInputs 的判定保持一致），生效时隐藏主输入槽输入块
  const autoFilledPrimary = Boolean(
    !isSalesComparison &&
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

  const handleSalesFiles = async (fileList: FileList | null) => {
    const files = fileList ? Array.from(fileList) : []
    if (files.length === 0) return
    const folderSlot = app.slots.find((slot) => slot.id === 'input_dir')
    const accept =
      folderSlot && folderSlot.accept.length > 0 ? folderSlot.accept : ['.xlsx', '.xls', '.csv']
    const invalid = files.find((file) => !matchesAccept(file.name, accept))
    if (invalid) {
      setActionError(`「${invalid.name}」格式不支持，请上传 ${accept.join(' / ')} 文件。`)
      if (salesFileInputRef.current) salesFileInputRef.current.value = ''
      return
    }

    setUploading(true)
    setActionError('')
    try {
      const response = await uploadFiles(files, app.id, 'input_dir')
      const uploadId =
        response.upload_id ??
        response.id ??
        response.uploads?.[0]?.upload_id ??
        response.uploads?.[0]?.id
      if (!uploadId) throw new Error('上传成功但未返回上传 ID')
      const names = response.files?.map((file) => file.name) ?? files.map((file) => file.name)
      const nextDetected = detectSourceKeys(names, sourceDefs)
      const currentSource = stringValue(inputs.source)
      const nextSource = nextDetected.includes(currentSource)
        ? currentSource
        : (nextDetected[0] ?? '')

      const previousToken = stringValue(inputs.input_dir)
      if (previousToken.startsWith('upload:')) {
        void deleteUpload(previousToken.slice(7)).catch(() => undefined)
      }
      setInputs((current) => ({
        ...current,
        input_dir: `upload:${uploadId}`,
        source: nextSource,
      }))
      setUploadedFiles(names)
      setPreferUpload(true)
      setErrors({})
      setPreflightResult(null)
      setActionError('')
    } catch (uploadError) {
      setActionError(messageOf(uploadError, '文件上传失败，请重试'))
    } finally {
      setUploading(false)
      if (salesFileInputRef.current) salesFileInputRef.current.value = ''
    }
  }

  const clearSalesFiles = () => {
    const token = stringValue(inputs.input_dir)
    if (token.startsWith('upload:')) {
      void deleteUpload(token.slice(7)).catch(() => undefined)
    }
    setPreferUpload(false)
    setUploadedFiles([])
    setInputs((current) => {
      const currentSource = stringValue(current.source)
      return {
        ...current,
        input_dir: scan?.path ?? '',
        source: localKeys.includes(currentSource) ? currentSource : (localKeys[0] ?? ''),
      }
    })
    setErrors({})
    setPreflightResult(null)
    setActionError('')
  }

  const validate = (): SlotValues | null => {
    const values = isSalesComparison ? inputs : effectiveInputs
    const nextErrors = validateSlots(isSalesComparison ? visibleSlots : app.slots, values)
    setErrors(nextErrors)
    if (Object.keys(nextErrors).length > 0) {
      setPreflightResult(null)
      setActionError('请先补全或修正标出的输入项。')
      return null
    }
    if (isSalesComparison) {
      if (activeMode === 'local') {
        if (!scan?.exists) {
          setPreflightResult(null)
          setActionError(
            scanQuery.isError
              ? messageOf(scanQuery.error, '本地目录扫描失败，请重试或上传文件。')
              : '本地工作目录下没有可读取的销量对比目录，请上传文件或在设置页配置工作目录。',
          )
          return null
        }
      } else if (!stringValue(inputs.input_dir).startsWith('upload:')) {
        setPreflightResult(null)
        setActionError('请先上传数据文件。')
        return null
      }
      if (detectedKeys.length === 0) {
        setPreflightResult(null)
        const sourceHint = sourceDefs.map((def) => def.title).join(' 或 ')
        setActionError(
          activeMode === 'local'
            ? `本地目录未检测到可用的数据源文件，请放入${sourceHint}文件后重新扫描，或上传文件。`
            : `未检测到可用的数据源文件，请上传${sourceHint}文件。`,
        )
        return null
      }
      if (!selectedSource) {
        setPreflightResult(null)
        setActionError('请选择一个已识别的数据源。')
        return null
      }
    }
    const normalized = normalizeInputs(app.slots, values)
    if (isSalesComparison) {
      normalized.input_dir =
        activeMode === 'local' && scan ? scan.path : stringValue(inputs.input_dir)
    }
    return normalized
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
    isUnifiedLayout ? (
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
              <h2 className="text-sm font-semibold">使用说明</h2>
            </div>
          </button>
        </div>
        {detailsOpen && <div className="p-4">{detailsContent}</div>}
      </section>
    ) : (
      <details className="surface-card p-4">
        <summary className="cursor-pointer text-sm font-medium">说明与处理细节</summary>
        <div className="mt-3">{detailsContent}</div>
      </details>
    )
  ) : null

  return (
    <div className="space-y-5">
      <section className="surface-card flex flex-wrap items-start justify-between gap-4 p-5 sm:p-6">
        <div className="min-w-0 flex-1">
          {(!isUnifiedLayout || mockActive) && (
            <div className="flex flex-wrap items-center gap-2">
              {!isUnifiedLayout && (
                <span className="rounded-full bg-canvas px-2 py-0.5 text-2xs text-ink-3">
                  {app.category || '数据处理'}
                </span>
              )}
              <MockBadge />
            </div>
          )}
          <h1 className="mt-2 text-[26px] leading-tight font-semibold tracking-[-0.02em]">
            {app.name}
          </h1>
          {!isRelationTable && <p className="mt-1 text-sm text-ink-3">{app.tagline}</p>}
        </div>
        <div className="flex flex-wrap items-center justify-end gap-2">
          {!isRelationTable && preflightHint}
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

      <div
        className={
          isUnifiedLayout
            ? 'grid items-start gap-5'
            : 'grid items-start gap-5 lg:grid-cols-[minmax(0,1.15fr)_minmax(280px,0.85fr)]'
        }
      >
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
                  {isSalesComparison && (
                    <span className="rounded-full bg-canvas px-2.5 py-1 text-2xs text-ink-3">
                      {sourceDefs.length > 1 ? '自动识别数据源' : '固定数据来源'}
                    </span>
                  )}
                  {isUnifiedLayout &&
                    !isSalesComparison &&
                    showLocalScan &&
                    scan?.exists &&
                    scan.files.length > 0 && (
                      <span className="inline-flex items-baseline gap-1.5 rounded-lg bg-brand-soft px-2.5 py-1 text-brand">
                        <span className="text-base leading-none font-semibold">
                          {scan.files.length}
                        </span>
                        <span className="text-2xs">个匹配文件</span>
                      </span>
                    )}
                </div>
                {isUnifiedLayout && !isSalesComparison && showLocalScan && (
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={activeBusy || uploading}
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
                      disabled={activeBusy || uploading || openingDir || !scan?.exists}
                      onClick={() => void handleOpenInputDir()}
                    >
                      {openingDir ? <LoaderCircle className="animate-spin" /> : <FolderOpen />}
                      {openingDir ? '正在打开…' : '打开输入目录'}
                    </Button>
                  </div>
                )}
              </div>
              {(actionError || (preflightResult && (!isUnifiedLayout || isSalesComparison))) && (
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
                  {preflightResult && (!isUnifiedLayout || isSalesComparison) && (
                    <PreflightResult result={preflightResult} />
                  )}
                </div>
              )}
              {isSalesComparison ? (
                <div className="space-y-5 p-4 sm:p-5">
                  <div className="rounded-xl border border-hairline bg-canvas/40 p-3.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex min-w-0 flex-wrap items-center gap-2">
                        <FolderOpen className="size-4 shrink-0 text-brand" />
                        <h3 className="text-sm font-medium">本地工作目录</h3>
                        {activeMode === 'local' && scan && scan.exists && (
                          <span className="rounded-full bg-ok-soft px-2 py-0.5 text-2xs text-ok">
                            当前读取
                          </span>
                        )}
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
                        {!scan && scanQuery.isPending && (
                          <span className="text-xs text-ink-3">正在读取工作目录…</span>
                        )}
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          disabled={actionsDisabled}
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
                          disabled={actionsDisabled || openingDir || !scan?.exists}
                          onClick={() => void handleOpenInputDir()}
                        >
                          {openingDir ? <LoaderCircle className="animate-spin" /> : <FolderOpen />}
                          {openingDir ? '正在打开…' : '打开输入目录'}
                        </Button>
                      </div>
                    </div>

                    {scanQuery.isError && !scan && (
                      <div
                        role="alert"
                        className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-danger/20 bg-danger-soft/50 px-3 py-2 text-xs text-danger"
                      >
                        <span>{messageOf(scanQuery.error, '本地目录扫描失败')}</span>
                        <Button
                          type="button"
                          size="xs"
                          variant="outline"
                          disabled={actionsDisabled}
                          onClick={handleRescan}
                        >
                          <RefreshCw />
                          重试
                        </Button>
                      </div>
                    )}

                    {!scan && scanQuery.isPending && (
                      <div className="mt-3 flex items-center gap-2 text-xs text-ink-3">
                        <LoaderCircle className="size-3.5 animate-spin" />
                        正在扫描本地目录…
                      </div>
                    )}

                    {scan && !scan.exists && (
                      <div className="mt-3 rounded-lg border border-warn/25 bg-warn-soft/60 px-3 py-2 text-xs leading-5 text-ink-2">
                        <p>
                          目录不存在：<span className="mono">{shortPath(scan.path, 2)}</span>
                          。请确认设置页的工作目录，或直接上传文件。
                        </p>
                        <Link
                          to="/settings"
                          className="mt-1 inline-flex text-xs font-medium text-brand hover:underline"
                        >
                          去设置页配置工作目录
                        </Link>
                      </div>
                    )}

                    {scan && scan.exists && scan.files.length === 0 && (
                      <p className="mt-3 rounded-lg border border-hairline bg-white px-3 py-2 text-xs leading-5 text-ink-3">
                        目录里暂未检测到匹配的表格文件（需匹配 {relationPatternList.join('、')} 与{' '}
                        {sourceDefs.map((def) => def.title).join(' / ')}
                        ）。放入文件后点「重新扫描」，或直接上传文件。
                      </p>
                    )}

                    {scan && scan.exists && scan.files.length > 0 && (
                      <div className="mt-3 overflow-hidden rounded-lg border border-hairline bg-white">
                        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline px-3 py-2 text-2xs text-ink-3">
                          <span>检测到 {scan.files.length} 个匹配文件</span>
                          <HintBadge
                            label="检查状态说明"
                            content="检查项与检查状态按本地扫描结果和后端预检规则判定：关系表需恰好 1 份；积加「销售表现」/领星「产品表现」通常需 4 个周期文件，数量不符标为周期数异常（预检警告）。"
                          />
                        </div>
                        <div className="max-h-64 overflow-auto">
                          <table className="w-full table-fixed border-collapse text-left text-xs">
                            <colgroup>
                              <col className="w-[27%]" />
                              <col />
                              <col className="w-[20%]" />
                              <col className="w-[16%]" />
                            </colgroup>
                            <thead className="sticky top-0 bg-canvas/90 text-2xs font-medium text-ink-3 backdrop-blur">
                              <tr className="border-b border-hairline">
                                <th scope="col" className="px-3 py-2 font-medium">
                                  检查项
                                </th>
                                <th scope="col" className="px-3 py-2 font-medium">
                                  检查到的文件名
                                </th>
                                <th scope="col" className="px-3 py-2 font-medium">
                                  来源 / 类型
                                </th>
                                <th scope="col" className="px-3 py-2 font-medium">
                                  检查状态
                                </th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-hairline">
                              {salesFileCheckRows.map((row) => (
                                <tr
                                  key={row.file.path || row.file.name}
                                  className="hover:bg-canvas/40"
                                >
                                  <td
                                    className="truncate px-3 py-2 text-ink-2"
                                    title={row.checkItem}
                                  >
                                    {row.checkItem}
                                  </td>
                                  <td className="px-3 py-2">
                                    <div
                                      className="truncate font-medium text-ink-2"
                                      title={row.file.path || row.file.name}
                                    >
                                      {row.file.name}
                                    </div>
                                    <div className="text-2xs text-ink-3">
                                      {fmtBytes(row.file.size_bytes)}
                                    </div>
                                  </td>
                                  <td className="px-3 py-2">
                                    <div className="flex flex-wrap items-center gap-1">
                                      {row.sources.map((sourceName) => (
                                        <span
                                          key={sourceName}
                                          title={sourceName}
                                          className={`inline-flex items-center rounded-full px-2 py-0.5 text-2xs leading-4 font-medium ring-1 ring-inset ${sourceBadgeClass(sourceName)}`}
                                        >
                                          {sourceTagLabel(sourceName)}
                                        </span>
                                      ))}
                                    </div>
                                  </td>
                                  <td className="px-3 py-2">
                                    <span
                                      title={row.statusHint}
                                      className={`inline-flex items-center rounded-full px-2 py-0.5 text-2xs font-medium whitespace-nowrap ${FILE_STATUS_CLASS[row.statusTone]}`}
                                    >
                                      {row.statusLabel}
                                    </span>
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    )}
                  </div>

                  <div>
                    <input
                      ref={salesFileInputRef}
                      type="file"
                      multiple
                      accept=".xlsx,.xls,.csv"
                      className="hidden"
                      onChange={(event) => void handleSalesFiles(event.target.files)}
                    />
                    {activeMode === 'upload' && uploadedFiles.length > 0 ? (
                      <div className="rounded-xl border border-brand-line bg-brand-soft/40 p-3.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="flex flex-wrap items-center gap-2 text-sm font-medium">
                            当前读取：上传文件（临时）
                            <span className="rounded-full bg-brand-soft px-2 py-0.5 text-2xs text-brand">
                              共 {uploadedFiles.length} 个
                            </span>
                          </span>
                          <div className="flex flex-wrap items-center gap-2">
                            {hasLocalSalesFiles && (
                              <Button
                                size="sm"
                                variant="outline"
                                disabled={actionsDisabled}
                                onClick={clearSalesFiles}
                              >
                                <FolderOpen />
                                改用本地目录文件
                              </Button>
                            )}
                            <Button
                              size="sm"
                              variant="outline"
                              disabled={actionsDisabled}
                              onClick={() => salesFileInputRef.current?.click()}
                            >
                              {uploading ? (
                                <LoaderCircle className="animate-spin" />
                              ) : (
                                <RefreshCw />
                              )}
                              {uploading ? '正在上传…' : '重新选择文件'}
                            </Button>
                            <button
                              type="button"
                              aria-label="移除已上传文件"
                              disabled={actionsDisabled}
                              onClick={clearSalesFiles}
                              className="rounded-lg p-1.5 text-ink-3 hover:bg-danger-soft hover:text-danger disabled:opacity-50"
                            >
                              <X className="size-4" />
                            </button>
                          </div>
                        </div>
                        <p className="mt-2 break-all text-xs leading-5 text-ink-3">
                          {uploadedFiles.length <= 3
                            ? uploadedFiles.join('、')
                            : `${uploadedFiles.slice(0, 3).join('、')} 等 ${uploadedFiles.length} 个文件`}
                        </p>
                      </div>
                    ) : !hasLocalSalesFiles ? (
                      <div className="rounded-xl border border-dashed border-hairline bg-canvas/60 p-5 text-center">
                        <p className="text-sm text-ink-2">
                          选择数据文件，系统会根据文件名自动识别数据源。
                        </p>
                        {scan && scan.exists && (
                          <p className="mt-1 text-xs text-ink-3">
                            本地目录「{shortPath(scan.path, 2)}
                            」暂未检测到可用数据源文件，可直接上传文件。
                          </p>
                        )}
                        <Button
                          className="mt-3"
                          variant="outline"
                          disabled={actionsDisabled}
                          onClick={() => salesFileInputRef.current?.click()}
                        >
                          {uploading ? <LoaderCircle className="animate-spin" /> : <FileUp />}
                          {uploading ? '正在上传…' : '选择并上传文件（可多选）'}
                        </Button>
                      </div>
                    ) : null}
                  </div>

                  <div>
                    <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
                      <h3 className="text-sm font-medium">数据源检测</h3>
                      <span className="text-xs text-ink-3">
                        {activeMode === 'local' ? '来源：本地工作目录' : '来源：已上传文件'}
                      </span>
                    </div>
                    {detectedKeys.length > 1 && (
                      <p className="mb-2 text-xs text-ink-3">
                        检测到多个数据源，请选择本次要处理的数据源。
                      </p>
                    )}
                    <div className="mb-3 flex flex-wrap items-center gap-2 rounded-xl border border-hairline bg-canvas/40 px-3.5 py-2.5 text-xs">
                      <span className="font-medium text-ink-2">关系表</span>
                      <span
                        className={
                          activeRelationFiles.length > 0
                            ? 'rounded-full bg-ok-soft px-2 py-0.5 text-2xs text-ok'
                            : 'rounded-full bg-danger-soft px-2 py-0.5 text-2xs text-danger'
                        }
                      >
                        {activeRelationFiles.length > 0 ? '已就绪' : '缺失'}
                      </span>
                      <span
                        className="min-w-0 flex-1 truncate text-ink-3"
                        title={
                          activeRelationFiles.length > 0
                            ? activeRelationFiles.join('、')
                            : relationPatternList.join('、')
                        }
                      >
                        {activeRelationFiles.length > 0
                          ? activeRelationFiles.length <= 2
                            ? activeRelationFiles.join('、')
                            : `${activeRelationFiles.slice(0, 2).join('、')} 等 ${activeRelationFiles.length} 个`
                          : `需匹配：${relationPatternList.join('、')}`}
                      </span>
                    </div>
                    <div
                      role="radiogroup"
                      aria-label="数据源检测"
                      className="grid gap-3 sm:grid-cols-2"
                    >
                      {sourceDefs.map((def) => {
                        const matchedFiles = matchedSourceFiles(def)
                        const recognized = matchedFiles.length > 0
                        const statusLabel = recognized ? '已就绪' : '缺失'
                        const selected = selectedSource === def.key
                        return (
                          <button
                            key={def.key}
                            type="button"
                            role="radio"
                            aria-checked={selected}
                            disabled={!recognized || actionsDisabled}
                            onClick={() => {
                              setInputs((current) => ({ ...current, source: def.key }))
                              setPreflightResult(null)
                              setActionError('')
                            }}
                            className={
                              selected
                                ? 'rounded-xl border border-brand bg-brand-soft/50 p-3.5 text-left transition-colors disabled:opacity-80'
                                : 'rounded-xl border border-hairline bg-white p-3.5 text-left transition-colors enabled:hover:border-brand/40 disabled:cursor-not-allowed disabled:opacity-80'
                            }
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-sm font-medium">{def.title}</span>
                              <span
                                className={
                                  recognized
                                    ? 'rounded-full bg-ok-soft px-2 py-0.5 text-2xs text-ok'
                                    : 'rounded-full bg-danger-soft px-2 py-0.5 text-2xs text-danger'
                                }
                              >
                                {statusLabel}
                              </span>
                            </div>
                            {recognized ? (
                              <p className="mt-2 text-xs leading-5 text-ink-3">
                                匹配 {matchedFiles.length} 个文件：
                                {matchedFiles.length <= 2
                                  ? matchedFiles.join('、')
                                  : `${matchedFiles.slice(0, 2).join('、')} 等`}
                              </p>
                            ) : (
                              <p className="mt-2 text-xs leading-5 text-ink-3">
                                需匹配：{def.patterns.join('、')}
                              </p>
                            )}
                          </button>
                        )
                      })}
                    </div>
                  </div>

                  {visibleSlots.length > 0 && (
                    <div className="divide-y divide-hairline rounded-xl border border-hairline">
                      {visibleSlots.map((slot) => (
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
                  )}
                </div>
              ) : (
                <>
                  {showLocalScan && (
                    <div className={isUnifiedLayout ? 'p-4' : 'border-b border-hairline p-4'}>
                      <LocalScanPanel
                        scan={scan}
                        isPending={scanQuery.isPending}
                        isError={scanQuery.isError}
                        errorMessage={messageOf(scanQuery.error, '本地目录扫描失败')}
                        isFetching={scanQuery.isFetching}
                        disabled={activeBusy || uploading}
                        openingDir={openingDir}
                        matchedCount={scan?.files.length ?? 0}
                        onRescan={handleRescan}
                        onOpen={() => void handleOpenInputDir()}
                        variant={isUnifiedLayout ? 'plain' : 'card'}
                        tableMaxHeightClass={isRelationTable ? 'max-h-[32rem]' : undefined}
                      />
                    </div>
                  )}
                  {isUnifiedLayout && preflightResult && (
                    <div className="border-t border-hairline px-4 py-3">
                      <PreflightResult result={preflightResult} />
                    </div>
                  )}
                  {visibleGenericSlots.length > 0 ? (
                    <div
                      className={
                        isUnifiedLayout
                          ? 'divide-y divide-hairline border-t border-hairline'
                          : 'divide-y divide-hairline'
                      }
                    >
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
              )}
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

          {isUnifiedLayout && detailsPanel}
          {isUnifiedLayout && (
            <DocsPanel
              app={app}
              collapsible
              contentHeightClass={isRelationTable ? 'max-h-[36rem]' : undefined}
            />
          )}
        </div>

        {!isUnifiedLayout && (
          <div className="min-w-0 space-y-5">
            {!isDownloadTemplate && (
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
                              <p className="mt-1 text-xs leading-5 text-ink-3">
                                {output.description}
                              </p>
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
            )}

            <DocsPanel app={app} />
            {detailsPanel}
          </div>
        )}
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
