import { useSyncExternalStore } from 'react'

/**
 * 记录每个接口最近一次数据来源，供页面角标显示「Mock 数据」。
 * - VITE_USE_MOCK=true 时强制 mock；
 * - 否则只要任意接口回退到 mock，角标就提示。
 */
export type DataSource = 'api' | 'mock'

const forcedMock = import.meta.env.VITE_USE_MOCK === 'true'
const resourceSource: Record<string, DataSource> = {}
const listeners = new Set<() => void>()

let mockActive = forcedMock

function recompute(): void {
  const next = forcedMock || Object.values(resourceSource).includes('mock')
  if (next === mockActive) return
  mockActive = next
  listeners.forEach((listener) => listener())
}

export function isMockForced(): boolean {
  return forcedMock
}

export function setResourceSource(resource: string, source: DataSource): void {
  resourceSource[resource] = source
  recompute()
}

export function isMockActive(): boolean {
  return mockActive
}

export function subscribeMockActive(listener: () => void): () => void {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export function useMockActive(): boolean {
  return useSyncExternalStore(subscribeMockActive, isMockActive, isMockActive)
}
