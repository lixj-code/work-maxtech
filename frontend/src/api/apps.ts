import { z } from 'zod'

import { ApiError, api } from './client'
import { getMockApp, getMockApps, getMockConfig, getMockHealth } from './mock'
import { isMockForced, setResourceSource } from './source'
import { AppConfigSchema, AppSpecSchema, AppsResponseSchema, HealthSchema } from './types'
import type { AppConfig, AppSpec, Health } from './types'

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

function parseAppsResponse(data: unknown): AppSpec[] {
  if (Array.isArray(data)) return z.array(AppSpecSchema).parse(data)
  return AppsResponseSchema.parse(data).apps
}

const SIDEBAR_HIDDEN_APP_IDS = new Set(['smoke'])

function filterSidebarApps(apps: AppSpec[]): AppSpec[] {
  return apps.filter((app) => !SIDEBAR_HIDDEN_APP_IDS.has(app.id))
}

function parseAppResponse(data: unknown): AppSpec {
  if (typeof data === 'object' && data !== null && 'app' in data) {
    return AppSpecSchema.parse((data as { app: unknown }).app)
  }
  return AppSpecSchema.parse(data)
}

/**
 * 应用列表。非强制 mock 时优先请求 `/api/apps`；
 * 网络不可达、非 2xx 或响应不符合契约时自动回退内置 mock，并点亮「Mock 数据」角标。
 */
export async function getApps(): Promise<AppSpec[]> {
  if (isMockForced()) {
    setResourceSource('apps', 'mock')
    return getMockApps()
  }

  try {
    const data = await api.get<unknown>('/apps')
    const apps = filterSidebarApps(parseAppsResponse(data))
    setResourceSource('apps', 'api')
    return apps
  } catch (error) {
    if (isAbortError(error)) throw error
    setResourceSource('apps', 'mock')
    return filterSidebarApps(await getMockApps())
  }
}

/** 单个应用规格。后端不可用时回退 mock；mock 中也没有该 id 时抛出原始错误。 */
export async function getApp(id: string): Promise<AppSpec> {
  if (isMockForced()) {
    setResourceSource('app', 'mock')
    const mock = await getMockApp(id)
    if (mock) return mock
    throw new ApiError('应用不存在', 404)
  }

  try {
    const data = await api.get<unknown>(`/apps/${encodeURIComponent(id)}`)
    const app = parseAppResponse(data)
    setResourceSource('app', 'api')
    return app
  } catch (error) {
    if (isAbortError(error)) throw error
    const mock = await getMockApp(id)
    if (mock) {
      setResourceSource('app', 'mock')
      return mock
    }
    throw error
  }
}

/** 运行配置（工作目录、并发、上传限制）。 */
export async function getConfig(): Promise<AppConfig> {
  if (isMockForced()) {
    setResourceSource('config', 'mock')
    return getMockConfig()
  }

  try {
    const data = await api.get<unknown>('/config')
    const config = AppConfigSchema.parse(data)
    setResourceSource('config', 'api')
    return config
  } catch (error) {
    if (isAbortError(error)) throw error
    setResourceSource('config', 'mock')
    return getMockConfig()
  }
}

/** 健康检查：`GET /api/health`（由 Vite 原样代理到 8000）。 */
export async function getHealth(): Promise<Health> {
  if (isMockForced()) {
    setResourceSource('health', 'mock')
    return getMockHealth()
  }

  try {
    const data = await api.get<unknown>('/health')
    const health = HealthSchema.parse(data)
    setResourceSource('health', 'api')
    return health
  } catch (error) {
    if (isAbortError(error)) throw error
    setResourceSource('health', 'mock')
    return getMockHealth()
  }
}
