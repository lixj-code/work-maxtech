import { Link } from 'react-router'
import { ArrowRight, FolderOpen, HardDrive, RefreshCw, Sparkles } from 'lucide-react'

import { resolveWorkspaceRoot } from '@/api/types'
import type { AppConfig, AppSpec } from '@/api/types'
import { AppIcon } from '@/components/AppIcon'
import { useApps, useConfig } from '@/hooks/queries'
import { groupApps, inputFolderLabel, outputFolderLabel, tabCount } from '@/lib/apps'

function AppCard({ app }: { app: AppSpec }) {
  const inputLabel = inputFolderLabel(app)
  const outputLabel = outputFolderLabel(app)
  const tabs = tabCount(app)

  return (
    <Link
      to={`/apps/${app.id}`}
      className="surface-card group flex min-w-0 flex-col p-4 transition duration-150 hover:-translate-y-0.5 hover:border-brand-line hover:shadow-[0_2px_4px_rgba(0,0,0,0.04),0_14px_30px_-18px_rgba(0,113,227,0.4)] focus-visible:ring-2 focus-visible:ring-brand/40 focus-visible:outline-none"
    >
      <div className="flex items-start gap-3">
        <span className="app-icon-tile flex size-10 shrink-0 items-center justify-center rounded-[11px] text-white">
          <AppIcon icon={app.icon} size={19} />
        </span>
        <div className="min-w-0 flex-1">
          <h3 className="truncate text-base font-semibold text-ink" title={app.name}>
            {app.name}
          </h3>
          <p className="mt-0.5 line-clamp-2 text-xs text-ink-3" title={app.tagline}>
            {app.tagline}
          </p>
        </div>
        <ArrowRight
          size={15}
          className="mt-1 shrink-0 text-ink-3/50 transition-transform group-hover:translate-x-0.5 group-hover:text-brand"
          aria-hidden="true"
        />
      </div>

      <dl className="mt-4 space-y-1.5 border-t border-hairline pt-3 text-2xs text-ink-3">
        <div className="flex min-w-0 items-center gap-2">
          <dt className="w-[52px] shrink-0">输入目录</dt>
          <dd className="mono min-w-0 flex-1 truncate text-ink-2" title={inputLabel}>
            {inputLabel}
          </dd>
        </div>
        <div className="flex min-w-0 items-center gap-2">
          <dt className="w-[52px] shrink-0">输出目录</dt>
          <dd className="mono min-w-0 flex-1 truncate text-ink-2" title={outputLabel}>
            {outputLabel}
          </dd>
        </div>
        <div className="flex items-center gap-2">
          <dt className="w-[52px] shrink-0">页签数</dt>
          <dd className="text-ink-2">{tabs} 个</dd>
        </div>
      </dl>
    </Link>
  )
}

function OverviewSkeleton() {
  return (
    <div className="space-y-6" aria-label="正在加载应用列表">
      {[0, 1].map((group) => (
        <div key={group}>
          <div className="mb-3 h-4 w-20 animate-pulse rounded bg-black/[0.06]" />
          <div className="grid gap-3 sm:grid-cols-2">
            {[0, 1].map((card) => (
              <div key={card} className="surface-card h-[168px] animate-pulse bg-white/60" />
            ))}
          </div>
        </div>
      ))}
    </div>
  )
}

function WorkspaceCard({ config, loading }: { config: AppConfig | undefined; loading: boolean }) {
  const root = config ? resolveWorkspaceRoot(config) : ''
  const workspace = config && typeof config.workspace !== 'string' ? config.workspace : undefined
  const dirs = workspace?.dirs ?? []

  return (
    <section className="surface-card p-5">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <span className="flex size-8 items-center justify-center rounded-[9px] bg-brand-soft text-brand">
            <HardDrive size={16} aria-hidden="true" />
          </span>
          <h2 className="text-base font-semibold">工作目录</h2>
        </div>
        <span className="rounded-full border border-hairline bg-canvas px-2 py-0.5 text-2xs text-ink-3">
          只读占位
        </span>
      </div>

      {loading ? (
        <div className="mt-4 space-y-3">
          <div className="h-[66px] animate-pulse rounded-xl bg-black/[0.05]" />
          <div className="h-10 animate-pulse rounded-xl bg-black/[0.05]" />
        </div>
      ) : config ? (
        <>
          <div className="mt-4 rounded-xl border border-hairline bg-canvas/70 p-3">
            <div className="text-2xs text-ink-3">当前工作目录</div>
            <div className="mono mt-1 break-all text-sm leading-relaxed text-ink">
              {root || '未设置'}
            </div>
          </div>

          {workspace?.outputs_dir && (
            <div className="mt-3 flex min-w-0 items-center gap-2 text-2xs text-ink-3">
              <span className="shrink-0">产物目录</span>
              <span
                className="mono min-w-0 flex-1 truncate text-ink-2"
                title={workspace.outputs_dir}
              >
                {workspace.outputs_dir}
              </span>
            </div>
          )}

          {dirs.length > 0 && (
            <div className="mt-4">
              <div className="mb-2 text-2xs text-ink-3">输入子目录</div>
              <div className="flex flex-wrap gap-1.5">
                {dirs.map((dir) => (
                  <span
                    key={dir.folder}
                    className={
                      dir.exists
                        ? 'inline-flex items-center gap-1.5 rounded-full bg-ok-soft px-2 py-1 text-2xs text-ok'
                        : 'inline-flex items-center gap-1.5 rounded-full bg-warn-soft px-2 py-1 text-2xs text-warn'
                    }
                    title={dir.exists ? '目录已存在' : '目录尚未创建'}
                  >
                    <span
                      className={
                        dir.exists ? 'size-1.5 rounded-full bg-ok' : 'size-1.5 rounded-full bg-warn'
                      }
                      aria-hidden="true"
                    />
                    {dir.folder}
                  </span>
                ))}
              </div>
            </div>
          )}

          <button
            type="button"
            disabled
            title="打开目录将在后续版本接入"
            className="mt-4 flex h-10 w-full cursor-not-allowed items-center justify-center gap-2 rounded-xl border border-hairline bg-white text-sm font-medium text-ink-2 opacity-60"
          >
            <FolderOpen size={16} aria-hidden="true" />
            打开目录
          </button>
          <p className="mt-2 text-center text-2xs text-ink-3">
            目录切换、补建与打开将在后续版本接入
          </p>
        </>
      ) : (
        <p className="mt-4 text-sm text-ink-3">暂无工作目录信息。</p>
      )}
    </section>
  )
}

export default function Overview() {
  const appsQuery = useApps()
  const configQuery = useConfig()
  const apps = appsQuery.data ?? []
  const groups = groupApps(apps)

  return (
    <div>
      <section className="mb-5">
        <div className="flex items-center gap-1.5 text-2xs font-semibold tracking-[0.12em] text-brand uppercase">
          <Sparkles size={13} aria-hidden="true" />
          数据工具台
        </div>
        <h1 className="mt-1.5 text-[28px] leading-tight font-semibold tracking-[-0.02em] text-ink">
          应用总览
        </h1>
        <p className="mt-1.5 max-w-2xl text-sm text-ink-3">
          按类别选择要运行的工具；源表放入工作目录对应子目录，产物统一写入 outputs。
        </p>
      </section>

      <div className="content-grid">
        <div className="min-w-0 space-y-6">
          {appsQuery.isLoading && <OverviewSkeleton />}

          {appsQuery.isError && (
            <div className="surface-card p-6">
              <h2 className="text-base font-semibold">应用列表加载失败</h2>
              <p className="mt-1.5 text-sm text-ink-3">
                {appsQuery.error instanceof Error
                  ? appsQuery.error.message
                  : '无法读取应用列表，请稍后重试。'}
              </p>
              <button
                type="button"
                onClick={() => void appsQuery.refetch()}
                className="mt-4 inline-flex h-9 items-center gap-2 rounded-[10px] border border-hairline bg-white px-3 text-sm text-ink-2 transition-colors hover:border-brand-line hover:text-brand focus-visible:ring-2 focus-visible:ring-brand/40 focus-visible:outline-none"
              >
                <RefreshCw size={14} aria-hidden="true" />
                重新加载
              </button>
            </div>
          )}

          {!appsQuery.isLoading && !appsQuery.isError && groups.length === 0 && (
            <div className="surface-card p-8 text-center">
              <h2 className="text-base font-semibold">暂无可用应用</h2>
              <p className="mt-1.5 text-sm text-ink-3">
                后端尚未返回任何 AppSpec，或 Mock 数据为空。
              </p>
            </div>
          )}

          {groups.map((group) => (
            <section key={group.category}>
              <div className="mb-2.5 flex items-center gap-2">
                <h2 className="text-sm font-semibold text-ink">{group.category}</h2>
                <span className="rounded-full bg-black/[0.05] px-2 py-0.5 text-2xs text-ink-3">
                  {group.apps.length}
                </span>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                {group.apps.map((app) => (
                  <AppCard key={app.id} app={app} />
                ))}
              </div>
            </section>
          ))}
        </div>

        <aside className="content-grid-side content-grid-side-first">
          <WorkspaceCard config={configQuery.data} loading={configQuery.isLoading} />
        </aside>
      </div>
    </div>
  )
}
