import { Link, matchPath, useLocation } from 'react-router'
import { ChevronRight, CircleCheck } from 'lucide-react'

import type { AppConfig, AppSpec, Health } from '@/api/types'
import { MockBadge } from '@/components/MockBadge'
import { findApp } from '@/lib/apps'

interface TopbarProps {
  apps: AppSpec[]
  config?: AppConfig
  health?: Health
}

interface Crumb {
  label: string
  to?: string
  tagline?: string
}

function resolveCrumbs(pathname: string, apps: AppSpec[]): Crumb[] {
  if (pathname === '/') return [{ label: '应用总览' }]
  if (pathname === '/runs') return [{ label: '应用总览', to: '/' }, { label: '运行记录' }]
  if (pathname === '/settings') return [{ label: '应用总览', to: '/' }, { label: '设置' }]

  const appMatch = matchPath('/apps/:id', pathname)
  if (appMatch) {
    const app = findApp(apps, appMatch.params.id)
    return [
      { label: '应用总览', to: '/' },
      {
        label: app?.name ?? appMatch.params.id ?? '应用',
        tagline: app?.tagline,
      },
    ]
  }

  return [{ label: '应用总览', to: '/' }, { label: '页面未找到' }]
}

export function Topbar({ apps, config, health }: TopbarProps) {
  const { pathname } = useLocation()
  const crumbs = resolveCrumbs(pathname, apps)
  const running = config?.counts?.running
  const queued = config?.counts?.queued

  return (
    <header className="glass-topbar sticky top-0 z-30 flex h-14 shrink-0 items-center gap-3 px-4 sm:px-6">
      <nav
        aria-label="面包屑"
        className="flex min-w-0 flex-1 items-center gap-1.5 overflow-hidden text-sm"
      >
        {crumbs.map((crumb, index) => {
          const isLast = index === crumbs.length - 1
          return (
            <div
              key={`${crumb.label}-${index}`}
              className={
                isLast
                  ? 'flex min-w-0 flex-1 items-center gap-2'
                  : 'flex shrink-0 items-center gap-1.5'
              }
            >
              {index > 0 && (
                <ChevronRight size={13} className="shrink-0 text-ink-3/70" aria-hidden="true" />
              )}
              {crumb.to && !isLast ? (
                <Link
                  to={crumb.to}
                  className="shrink-0 rounded text-ink-3 transition-colors hover:text-brand focus-visible:ring-2 focus-visible:ring-brand/40 focus-visible:outline-none"
                >
                  {crumb.label}
                </Link>
              ) : (
                <span
                  className={isLast ? 'truncate font-semibold text-ink' : 'shrink-0 text-ink-3'}
                  title={crumb.label}
                >
                  {crumb.label}
                </span>
              )}
              {isLast && crumb.tagline && (
                <>
                  <span className="shrink-0 text-ink-3/50" aria-hidden="true">
                    ·
                  </span>
                  <span
                    className="min-w-0 flex-1 truncate text-xs font-normal text-ink-3"
                    title={crumb.tagline}
                  >
                    {crumb.tagline}
                  </span>
                </>
              )}
            </div>
          )
        })}
      </nav>

      <div className="flex shrink-0 items-center gap-2">
        {config && (
          <div className="hidden items-center gap-1.5 rounded-full border border-hairline bg-white/70 px-2.5 py-1 text-2xs text-ink-2 md:flex">
            <CircleCheck
              size={12}
              className={health?.status === 'ok' ? 'text-ok' : 'text-ink-3'}
              aria-hidden="true"
            />
            <span className="tabular-nums">
              运行中 {running ?? 0} · 排队 {queued ?? 0}
            </span>
            <span className="text-ink-3/50" aria-hidden="true">
              |
            </span>
            <span className="tabular-nums">并发上限 {config.max_concurrent}</span>
          </div>
        )}
        <MockBadge />
      </div>
    </header>
  )
}
