import { matchPath, useLocation } from 'react-router'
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
}

function resolveCrumbs(pathname: string, apps: AppSpec[]): Crumb[] {
  if (pathname === '/runs') return [{ label: '运行记录' }]
  if (pathname === '/settings') return [{ label: '设置' }]

  const appMatch = matchPath('/apps/:id', pathname)
  if (appMatch) {
    const app = findApp(apps, appMatch.params.id)
    return [{ label: app?.name ?? appMatch.params.id ?? '应用' }]
  }

  return [{ label: '页面未找到' }]
}

export function Topbar({ apps, config, health }: TopbarProps) {
  const { pathname } = useLocation()
  const crumbs = resolveCrumbs(pathname, apps)
  const running = config?.counts?.running ?? 0
  const queued = config?.counts?.queued ?? 0
  const hasActive = running > 0 || queued > 0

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
              {isLast && (
                <span className="truncate font-semibold text-ink" title={crumb.label}>
                  {crumb.label}
                </span>
              )}
            </div>
          )
        })}
      </nav>

      <div className="flex shrink-0 items-center gap-2">
        {config && (
          <div className="hidden items-center gap-1.5 rounded-full border border-hairline bg-white/70 px-2.5 py-1 text-2xs text-ink-2 md:flex">
            {hasActive ? (
              <CircleCheck
                size={12}
                className={health?.status === 'ok' ? 'text-ok' : 'text-ink-3'}
                aria-hidden="true"
              />
            ) : null}
            <span className="tabular-nums">
              {hasActive
                ? `运行中 ${running} · 排队 ${queued} · 上限 ${config.max_concurrent}`
                : `并发上限 ${config.max_concurrent}`}
            </span>
          </div>
        )}
        <MockBadge />
      </div>
    </header>
  )
}
