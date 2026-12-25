import { useQuery } from '@tanstack/react-query'

import { getApp, getApps, getConfig, getHealth } from '@/api/apps'

export const queryKeys = {
  apps: ['apps'] as const,
  app: (id: string) => ['app', id] as const,
  config: ['config'] as const,
  health: ['health'] as const,
}

export function useApps() {
  return useQuery({ queryKey: queryKeys.apps, queryFn: getApps })
}

export function useApp(id: string | undefined) {
  return useQuery({
    queryKey: queryKeys.app(id ?? ''),
    queryFn: () => getApp(id ?? ''),
    enabled: Boolean(id),
  })
}

export function useConfig() {
  return useQuery({ queryKey: queryKeys.config, queryFn: getConfig })
}

export function useHealth() {
  return useQuery({ queryKey: queryKeys.health, queryFn: getHealth })
}
