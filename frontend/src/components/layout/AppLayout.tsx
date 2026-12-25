import { useEffect, useState } from 'react'
import { Outlet } from 'react-router'

import { useApps, useConfig, useHealth } from '@/hooks/queries'
import { Sidebar } from './Sidebar'
import { Topbar } from './Topbar'

const SIDEBAR_KEY = 'maxtech.sidebar.collapsed'

function readCollapsed(): boolean {
  try {
    return window.localStorage.getItem(SIDEBAR_KEY) === '1'
  } catch {
    return false
  }
}

export function AppLayout() {
  const { data: apps = [], isLoading: appsLoading } = useApps()
  const { data: config } = useConfig()
  const { data: health } = useHealth()
  const [collapsed, setCollapsed] = useState(readCollapsed)

  useEffect(() => {
    try {
      window.localStorage.setItem(SIDEBAR_KEY, collapsed ? '1' : '0')
    } catch {
      /* localStorage 不可用时仅本次会话生效 */
    }
  }, [collapsed])

  return (
    <div className="flex min-h-screen bg-canvas text-ink">
      <Sidebar
        apps={apps}
        loading={appsLoading}
        collapsed={collapsed}
        onToggle={() => setCollapsed((value) => !value)}
        health={health}
      />
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar apps={apps} config={config} health={health} />
        <main className="mx-auto w-full max-w-[1440px] flex-1 px-4 py-5 sm:px-6 lg:px-8 lg:py-7">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
