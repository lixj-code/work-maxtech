import { useMemo, useState } from 'react'
import { NavLink } from 'react-router'
import {
  ChevronDown,
  ChevronRight,
  History,
  LayoutGrid,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  Workflow,
} from 'lucide-react'

import type { AppSpec, Health } from '@/api/types'
import { AppIcon } from '@/components/AppIcon'
import { groupApps } from '@/lib/apps'
import { cn } from '@/lib/utils'

interface SidebarProps {
  apps: AppSpec[]
  loading: boolean
  collapsed: boolean
  onToggle: () => void
  health?: Health
}

const navLinkBase =
  'flex h-9 items-center gap-2.5 rounded-[10px] px-2.5 text-sm transition-colors outline-none focus-visible:ring-2 focus-visible:ring-brand/40'

function HealthDot({ health }: { health?: Health }) {
  const ok = health?.status === 'ok'
  return (
    <span
      className={cn(
        'size-2 shrink-0 rounded-full',
        ok ? 'bg-ok' : health ? 'bg-warn' : 'bg-ink-3/40',
      )}
      aria-hidden="true"
    />
  )
}

export function Sidebar({ apps, loading, collapsed, onToggle, health }: SidebarProps) {
  const [closedGroups, setClosedGroups] = useState<Record<string, boolean>>({})
  const groups = useMemo(() => groupApps(apps), [apps])
  const ok = health?.status === 'ok'

  function toggleGroup(category: string) {
    setClosedGroups((current) => ({ ...current, [category]: !current[category] }))
  }

  return (
    <aside
      className={cn(
        'glass-sidebar sticky top-0 z-40 flex h-screen shrink-0 flex-col transition-[width] duration-200',
        collapsed ? 'w-[76px]' : 'w-[248px]',
      )}
    >
      <div
        className={cn(
          'flex h-14 shrink-0 items-center gap-2 border-b border-hairline px-3',
          collapsed && 'justify-center px-2',
        )}
      >
        {!collapsed && (
          <>
            <div className="app-icon-tile flex size-8 shrink-0 items-center justify-center rounded-[10px] text-white">
              <Workflow size={17} aria-hidden="true" />
            </div>
            <div className="min-w-0 flex-1 leading-tight">
              <div className="truncate text-sm font-semibold text-ink">数据工具台</div>
              <div className="truncate text-2xs text-ink-3">MaxTech 自动化</div>
            </div>
          </>
        )}
        <button
          type="button"
          onClick={onToggle}
          className="flex size-8 shrink-0 items-center justify-center rounded-[9px] text-ink-3 transition-colors hover:bg-black/[0.05] hover:text-ink focus-visible:ring-2 focus-visible:ring-brand/40 focus-visible:outline-none"
          title={collapsed ? '展开侧栏' : '收起侧栏'}
          aria-label={collapsed ? '展开侧栏' : '收起侧栏'}
        >
          {collapsed ? (
            <PanelLeftOpen size={17} aria-hidden="true" />
          ) : (
            <PanelLeftClose size={17} aria-hidden="true" />
          )}
        </button>
      </div>

      <nav className="min-h-0 flex-1 overflow-y-auto px-2.5 py-3" aria-label="主导航">
        <NavLink
          to="/"
          end
          className={({ isActive }) =>
            cn(
              navLinkBase,
              collapsed && 'justify-center px-0',
              isActive
                ? 'bg-brand-soft font-semibold text-brand'
                : 'text-ink-2 hover:bg-black/[0.04] hover:text-ink',
            )
          }
          title={collapsed ? '应用总览' : undefined}
        >
          <LayoutGrid size={17} className="shrink-0" aria-hidden="true" />
          {!collapsed && <span className="truncate">应用总览</span>}
        </NavLink>

        <div className="my-3 h-px bg-hairline" />

        {loading && (
          <div className={cn('space-y-2 px-1', collapsed && 'space-y-1.5 px-0')}>
            {[0, 1, 2, 3].map((item) => (
              <div
                key={item}
                className={cn(
                  'h-8 animate-pulse rounded-[10px] bg-black/[0.045]',
                  collapsed && 'mx-auto size-8',
                )}
              />
            ))}
          </div>
        )}

        {!loading &&
          groups.map((group) => {
            const closed = Boolean(closedGroups[group.category])
            return (
              <div key={group.category} className="mb-2 last:mb-0">
                {!collapsed && (
                  <button
                    type="button"
                    onClick={() => toggleGroup(group.category)}
                    className="mb-1 flex w-full items-center gap-1 rounded-md px-2 py-1 text-2xs font-semibold tracking-wide text-ink-3 uppercase transition-colors hover:text-ink-2 focus-visible:ring-2 focus-visible:ring-brand/40 focus-visible:outline-none"
                    aria-expanded={!closed}
                  >
                    {closed ? (
                      <ChevronRight size={12} aria-hidden="true" />
                    ) : (
                      <ChevronDown size={12} aria-hidden="true" />
                    )}
                    <span className="min-w-0 flex-1 truncate text-left">{group.category}</span>
                    <span className="font-normal tabular-nums">{group.apps.length}</span>
                  </button>
                )}
                {collapsed && <div className="mx-auto my-2 h-px w-7 bg-hairline" />}
                {!closed && (
                  <div className="space-y-1">
                    {group.apps.map((app) => (
                      <NavLink
                        key={app.id}
                        to={`/apps/${app.id}`}
                        className={({ isActive }) =>
                          cn(
                            navLinkBase,
                            'h-auto min-h-9 py-1.5',
                            collapsed && 'justify-center px-0',
                            isActive
                              ? 'bg-brand-soft font-semibold text-brand'
                              : 'text-ink-2 hover:bg-black/[0.04] hover:text-ink',
                          )
                        }
                        title={collapsed ? `${app.name} · ${app.tagline}` : undefined}
                      >
                        <span
                          className={cn(
                            'app-icon-tile flex size-7 shrink-0 items-center justify-center rounded-[8px] text-white',
                            collapsed && 'size-8',
                          )}
                        >
                          <AppIcon icon={app.icon} size={collapsed ? 16 : 14} />
                        </span>
                        {!collapsed && (
                          <span className="min-w-0 flex-1">
                            <span className="block truncate">{app.name}</span>
                            <span className="block truncate text-2xs font-normal text-ink-3">
                              {app.tagline}
                            </span>
                          </span>
                        )}
                      </NavLink>
                    ))}
                  </div>
                )}
              </div>
            )
          })}

        {!loading && groups.length === 0 && !collapsed && (
          <p className="px-2 py-2 text-2xs text-ink-3">暂无可用应用</p>
        )}
      </nav>

      <div className="shrink-0 border-t border-hairline px-2.5 py-2">
        <NavLink
          to="/runs"
          className={({ isActive }) =>
            cn(
              navLinkBase,
              collapsed && 'justify-center px-0',
              isActive
                ? 'bg-brand-soft font-semibold text-brand'
                : 'text-ink-2 hover:bg-black/[0.04] hover:text-ink',
            )
          }
          title={collapsed ? '运行记录' : undefined}
        >
          <History size={17} className="shrink-0" aria-hidden="true" />
          {!collapsed && <span className="truncate">运行记录</span>}
        </NavLink>
        <NavLink
          to="/settings"
          className={({ isActive }) =>
            cn(
              navLinkBase,
              collapsed && 'justify-center px-0',
              isActive
                ? 'bg-brand-soft font-semibold text-brand'
                : 'text-ink-2 hover:bg-black/[0.04] hover:text-ink',
            )
          }
          title={collapsed ? '设置' : undefined}
        >
          <Settings size={17} className="shrink-0" aria-hidden="true" />
          {!collapsed && <span className="truncate">设置</span>}
        </NavLink>
      </div>

      <div
        className={cn(
          'flex shrink-0 items-center gap-2 border-t border-hairline px-4 py-3 text-2xs text-ink-3',
          collapsed && 'justify-center px-2',
        )}
        title={collapsed ? `服务状态：${ok ? '正常' : health ? '异常' : '未知'}` : undefined}
      >
        <HealthDot health={health} />
        {!collapsed && (
          <div className="min-w-0 flex-1 leading-tight">
            <div className="truncate text-ink-2">
              {ok ? '服务正常' : health ? '服务异常' : '服务状态未知'}
            </div>
            <div className="truncate">
              {health?.version ? `v${health.version} · ` : ''}
              127.0.0.1:{health?.port ?? 8000}
            </div>
          </div>
        )}
      </div>
    </aside>
  )
}
