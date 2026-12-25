import { ApiError, api } from './client'
import { mockPatchConfig, mockShutdown } from './mock'
import { isMockForced } from './source'
import { AppConfigSchema } from './types'
import type { AppConfig } from './types'

export interface ConfigPatch {
  concurrency?: number
  workspace_root?: string
}

export async function patchConfig(patch: ConfigPatch): Promise<AppConfig> {
  if (isMockForced()) return mockPatchConfig(patch)
  try {
    return AppConfigSchema.parse(await api.patch<unknown>('/config', patch))
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 0)) throw error
    return mockPatchConfig(patch)
  }
}

export async function shutdownService(): Promise<{ ok: boolean }> {
  if (isMockForced()) return mockShutdown()
  try {
    return await api.post<{ ok: boolean }>('/shutdown', {})
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 0)) throw error
    return mockShutdown()
  }
}
