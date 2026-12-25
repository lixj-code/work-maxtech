import { ApiError, api } from './client'
import { mockGetWorkspace, mockListFs, mockSetWorkspace, mockTidyWorkspace } from './mock'
import { isMockForced, setResourceSource } from './source'
import { FsListSchema, TidyResponseSchema, WorkspaceInfoSchema } from './types'
import type { FsList, TidyResponse, WorkspaceInfo } from './types'

function networkFailure(error: unknown): boolean {
  return error instanceof ApiError && error.status === 0
}

export async function getWorkspace(): Promise<WorkspaceInfo> {
  if (isMockForced()) {
    setResourceSource('workspace', 'mock')
    return mockGetWorkspace()
  }
  try {
    const data = await api.get<unknown>('/workspace')
    setResourceSource('workspace', 'api')
    return WorkspaceInfoSchema.parse(data)
  } catch (error) {
    if (!networkFailure(error)) throw error
    setResourceSource('workspace', 'mock')
    return mockGetWorkspace()
  }
}

export async function setWorkspace(root: string): Promise<WorkspaceInfo> {
  if (isMockForced()) return mockSetWorkspace(root)
  try {
    const data = await api.post<unknown>('/workspace', { root })
    return WorkspaceInfoSchema.parse(data)
  } catch (error) {
    if (!networkFailure(error)) throw error
    return mockSetWorkspace(root)
  }
}

export async function openWorkspace(path: string): Promise<{ ok: boolean }> {
  if (isMockForced()) return { ok: true }
  try {
    return await api.post<{ ok: boolean }>('/workspace/open', { path })
  } catch (error) {
    if (!networkFailure(error)) throw error
    return { ok: true }
  }
}

export async function tidyWorkspace(): Promise<TidyResponse> {
  if (isMockForced()) return mockTidyWorkspace()
  try {
    return TidyResponseSchema.parse(await api.post<unknown>('/workspace/tidy', {}))
  } catch (error) {
    if (!networkFailure(error)) throw error
    return mockTidyWorkspace()
  }
}

export async function listFs(path?: string): Promise<FsList> {
  if (isMockForced()) return mockListFs(path)
  try {
    return FsListSchema.parse(await api.get<unknown>('/fs/list', { query: { path } }))
  } catch (error) {
    if (!networkFailure(error)) throw error
    return mockListFs(path)
  }
}
