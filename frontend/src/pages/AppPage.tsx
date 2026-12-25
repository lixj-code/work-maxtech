import { useState } from 'react'
import { Link, useParams } from 'react-router'
import {
  ArrowLeft,
  BookOpen,
  Database,
  FileOutput,
  Package,
  Play,
  RefreshCw,
  SearchX,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'

import { useApp } from '@/hooks/queries'
import { InlineText } from '@/components/InlineText'
import { inputFolderLabel, outputFolderLabel, tabCount } from '@/lib/apps'

type TabId = 'prepare' | 'run' | 'outputs' | 'docs'

interface TabDef {
  id: TabId
  label: string
  title: string
  description: string
  icon: LucideIcon
}

const TABS: TabDef[] = [
  {
    id: 'prepare',
    label: '数据准备',
    title: '数据准备',
    description:
      '这里将展示输入槽位、来源识别结果以及上传或路径选择。当前为 W1 骨架占位，真实交互在 W2（F4）接入。',
    icon: Database,
  },
  {
    id: 'run',
    label: '开始处理',
    title: '开始处理',
    description:
      '这里将展示运行参数、预检结果与开始处理按钮。当前为 W1 骨架占位，真实交互在 W2（F4）接入。',
    icon: Play,
  },
  {
    id: 'outputs',
    label: '产物',
    title: '产物',
    description: '这里将展示 outputs 目录中的历史产物、文件信息与下载入口。当前为 W1 骨架占位。',
    icon: Package,
  },
  {
    id: 'docs',
    label: '文档',
    title: '文档',
    description: '这里将展示应用操作文档、输入示例与输出示例。当前为 W1 骨架占位。',
    icon: BookOpen,
  },
]

const STAGE_COLORS = [
  'bg-brand',
  'bg-[#4aa3ff]',
  'bg-[#34c759]',
  'bg-[#ff9f0a]',
  'bg-[#af52de]',
  'bg-[#5ac8fa]',
]

function AppPageSkeleton() {
  return (
    <div className="content-grid" aria-label="正在加载应用信息">
      <div className="min-w-0 space-y-5">
        <div className="surface-card h-[210px] animate-pulse bg-white/60" />
        <div className="surface-card h-[240px] animate-pulse bg-white/60" />
      </div>
      <div className="surface-card h-[230px] animate-pulse bg-white/60" />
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
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex h-9 items-center gap-2 rounded-[10px] border border-hairline bg-white px-3 text-sm text-ink-2 transition-colors hover:border-brand-line hover:text-brand focus-visible:ring-2 focus-visible:ring-brand/40 focus-visible:outline-none"
        >
          <RefreshCw size={14} aria-hidden="true" />
          重试
        </button>
        <Link
          to="/"
          className="inline-flex h-9 items-center gap-2 rounded-[10px] bg-brand px-3 text-sm font-medium text-white transition-colors hover:bg-[#0062c4] focus-visible:ring-2 focus-visible:ring-brand/40 focus-visible:outline-none"
        >
          <ArrowLeft size={14} aria-hidden="true" />
          返回应用总览
        </Link>
      </div>
    </div>
  )
}

function AppDetail({ id }: { id: string | undefined }) {
  const appQuery = useApp(id)
  const [activeTab, setActiveTab] = useState<TabId>('prepare')

  if (appQuery.isLoading) return <AppPageSkeleton />

  if (appQuery.isError || !appQuery.data) {
    const message =
      appQuery.error instanceof Error ? appQuery.error.message : '应用不存在或加载失败'
    return <AppUnavailable id={id} message={message} onRetry={() => void appQuery.refetch()} />
  }

  const app = appQuery.data
  const paragraphs = app.description
    .split(/\n\s*\n/)
    .map((paragraph) => paragraph.trim())
    .filter(Boolean)
  const activeTabDef = TABS.find((tab) => tab.id === activeTab) ?? TABS[0]
  const ActiveIcon = activeTabDef.icon
  const totalWeight = app.stages.reduce((sum, stage) => sum + Math.max(stage.weight, 0), 0)

  return (
    <div className="content-grid">
      <div className="min-w-0 space-y-5">
        <section className="surface-card p-5 sm:p-6">
          <div className="text-2xs font-semibold tracking-[0.12em] text-ink-3 uppercase">
            这个工具做什么
          </div>
          <div className="mt-3 space-y-3 text-sm leading-7 text-ink-2">
            {paragraphs.length > 0 ? (
              paragraphs.map((paragraph, index) => (
                <p key={index} className="whitespace-pre-line">
                  <InlineText text={paragraph} />
                </p>
              ))
            ) : (
              <p>{app.tagline}</p>
            )}
          </div>
        </section>

        <section className="surface-card p-5 sm:p-6">
          <div className="flex items-start justify-between gap-3">
            <div>
              <div className="text-2xs font-semibold tracking-[0.12em] text-ink-3 uppercase">
                处理流程
              </div>
              <h2 className="mt-1 text-base font-semibold">阶段与权重</h2>
            </div>
            <span className="rounded-full border border-hairline bg-canvas px-2.5 py-1 text-2xs text-ink-3">
              {app.stages.length} 个阶段
            </span>
          </div>

          {app.stages.length > 0 ? (
            <>
              <div
                className="mt-4 flex h-2.5 overflow-hidden rounded-full bg-black/[0.05]"
                aria-hidden="true"
              >
                {app.stages.map((stage, index) => (
                  <span
                    key={stage.id}
                    className={STAGE_COLORS[index % STAGE_COLORS.length]}
                    style={{
                      flexGrow: totalWeight > 0 ? Math.max(stage.weight, 0) : 1,
                      flexBasis: 0,
                    }}
                  />
                ))}
              </div>

              <ol className="mt-4 space-y-2">
                {app.stages.map((stage, index) => (
                  <li
                    key={stage.id}
                    className="flex items-center gap-3 rounded-[10px] border border-hairline bg-white px-3 py-2"
                  >
                    <span className="mono flex size-6 shrink-0 items-center justify-center rounded-full bg-canvas text-2xs font-semibold text-ink-3">
                      {index + 1}
                    </span>
                    <span className="min-w-0 flex-1 truncate text-sm text-ink" title={stage.label}>
                      {stage.label}
                    </span>
                    <span className="mono shrink-0 text-xs text-ink-3">{stage.weight}%</span>
                  </li>
                ))}
              </ol>
            </>
          ) : (
            <p className="mt-3 text-sm text-ink-3">该应用没有声明处理阶段。</p>
          )}
        </section>

        <section className="surface-card overflow-hidden">
          <div
            role="tablist"
            aria-label="应用工作区"
            className="flex gap-1 overflow-x-auto border-b border-hairline px-3 pt-2"
          >
            {TABS.map((tab) => {
              const selected = tab.id === activeTab
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  id={`tab-${tab.id}`}
                  aria-selected={selected}
                  aria-controls={`panel-${tab.id}`}
                  onClick={() => setActiveTab(tab.id)}
                  className={
                    selected
                      ? 'shrink-0 border-b-2 border-brand px-3 py-2.5 text-sm font-semibold text-brand focus-visible:ring-2 focus-visible:ring-brand/40 focus-visible:outline-none'
                      : 'shrink-0 border-b-2 border-transparent px-3 py-2.5 text-sm text-ink-3 transition-colors hover:text-ink focus-visible:ring-2 focus-visible:ring-brand/40 focus-visible:outline-none'
                  }
                >
                  {tab.label}
                </button>
              )
            })}
          </div>
          <div
            role="tabpanel"
            id={`panel-${activeTabDef.id}`}
            aria-labelledby={`tab-${activeTabDef.id}`}
            className="p-5 sm:p-6"
          >
            <div className="flex items-start gap-3">
              <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-brand-soft text-brand">
                <ActiveIcon size={18} aria-hidden="true" />
              </span>
              <div className="min-w-0">
                <h3 className="text-base font-semibold">{activeTabDef.title}</h3>
                <p className="mt-1.5 max-w-2xl text-sm leading-6 text-ink-3">
                  {activeTabDef.description}
                </p>
              </div>
            </div>
          </div>
        </section>
      </div>

      <aside className="content-grid-side space-y-4">
        <section className="surface-card p-5">
          <div className="flex items-center gap-2">
            <span className="flex size-8 items-center justify-center rounded-[9px] bg-brand-soft text-brand">
              <FileOutput size={16} aria-hidden="true" />
            </span>
            <h2 className="text-base font-semibold">应用信息</h2>
          </div>
          <dl className="mt-4 space-y-3 text-sm">
            <div className="flex min-w-0 items-start justify-between gap-4">
              <dt className="shrink-0 text-ink-3">分类</dt>
              <dd className="min-w-0 truncate text-right text-ink-2">{app.category || '其他'}</dd>
            </div>
            <div className="flex min-w-0 items-start justify-between gap-4">
              <dt className="shrink-0 text-ink-3">模板</dt>
              <dd className="text-right text-ink-2">
                {app.template === 'download' ? '采集下载' : '合并计算'}
              </dd>
            </div>
            <div className="flex min-w-0 items-start justify-between gap-4">
              <dt className="shrink-0 text-ink-3">输入目录</dt>
              <dd
                className="mono min-w-0 truncate text-right text-xs text-ink-2"
                title={inputFolderLabel(app)}
              >
                {inputFolderLabel(app)}
              </dd>
            </div>
            <div className="flex min-w-0 items-start justify-between gap-4">
              <dt className="shrink-0 text-ink-3">输出目录</dt>
              <dd
                className="mono min-w-0 truncate text-right text-xs text-ink-2"
                title={outputFolderLabel(app)}
              >
                {outputFolderLabel(app)}
              </dd>
            </div>
            <div className="flex items-center justify-between gap-4">
              <dt className="text-ink-3">页签数</dt>
              <dd className="text-ink-2">{tabCount(app)} 个</dd>
            </div>
            <div className="flex items-center justify-between gap-4">
              <dt className="text-ink-3">数据来源</dt>
              <dd className="text-ink-2">{app.data_sources.length} 类</dd>
            </div>
          </dl>
        </section>

        <section className="surface-card p-5">
          <h2 className="text-base font-semibold">后续交互</h2>
          <p className="mt-2 text-sm leading-6 text-ink-3">
            W1 只提供路由、布局与契约骨架。数据准备、任务启动、产物列表与文档展示将在
            W2（F4）接入真实交互。
          </p>
        </section>
      </aside>
    </div>
  )
}

export default function AppPage() {
  const { id } = useParams<{ id: string }>()
  return <AppDetail key={id ?? 'missing'} id={id} />
}
