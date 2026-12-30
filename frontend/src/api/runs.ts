import { z } from 'zod'

import { API_BASE, ApiError, api } from './client'
import {
  mockCancelRun,
  mockClearRuns,
  mockGetRun,
  mockListRuns,
  mockOpenArtifact,
  mockOpenOutput,
  mockPreflight,
  mockStartRun,
} from './mock'
import { isMockForced, setResourceSource } from './source'
import {
  PreflightSchema,
  PreviewResultSchema,
  RunSchema,
  RunsResponseSchema,
  StartRunResponseSchema,
} from './types'
import type { Artifact, Preflight, PreviewResult, Run, RunStatus } from './types'

export interface RunFilters {
  app_id?: string
  status?: RunStatus
  date_from?: string
  date_to?: string
  limit?: number
}

export interface RunStreamEvent {
  event: 'stage' | 'log' | 'progress' | 'done' | 'summary' | 'artifact' | 'warnings' | 'error'
  data: unknown
}

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

function isNetworkError(error: unknown): boolean {
  return error instanceof ApiError && error.status === 0
}

function parseRun(data: unknown): Run {
  if (typeof data === 'object' && data !== null && 'run' in data) {
    return RunSchema.parse((data as { run: unknown }).run)
  }
  return RunSchema.parse(data)
}

export async function preflight(
  appId: string,
  inputs: Record<string, unknown>,
): Promise<Preflight> {
  if (isMockForced()) {
    setResourceSource('preflight', 'mock')
    return mockPreflight(appId, inputs)
  }

  try {
    const data = await api.post<unknown>('/runs/preflight', { app_id: appId, inputs })
    const result = PreflightSchema.parse(data)
    setResourceSource('preflight', 'api')
    return result
  } catch (error) {
    if (isAbortError(error) || !isNetworkError(error)) throw error
    setResourceSource('preflight', 'mock')
    return mockPreflight(appId, inputs)
  }
}

export async function startRun(
  appId: string,
  inputs: Record<string, unknown>,
  options: Record<string, unknown> = {},
): Promise<Run> {
  if (isMockForced()) {
    setResourceSource('runs', 'mock')
    return mockStartRun(appId, inputs, options)
  }

  try {
    const data = await api.post<unknown>('/runs', { app_id: appId, inputs, options })
    const parsed = StartRunResponseSchema.parse(data)
    const run =
      parsed.run ?? RunSchema.parse({ run_id: parsed.run_id, app_id: appId, status: 'queued' })
    setResourceSource('runs', 'api')
    return run
  } catch (error) {
    if (isAbortError(error) || !isNetworkError(error)) throw error
    setResourceSource('runs', 'mock')
    return mockStartRun(appId, inputs, options)
  }
}

export async function previewApp(
  appId: string,
  inputs: Record<string, unknown>,
): Promise<PreviewResult> {
  if (isMockForced()) return { groups: [], total: 0 }
  const data = await api.post<unknown>(`/apps/${encodeURIComponent(appId)}/preview`, { inputs })
  return PreviewResultSchema.parse(data)
}

export async function runAction(id: string, actionId: string): Promise<Run> {
  const data = await api.post<unknown>(
    `/runs/${encodeURIComponent(id)}/actions/${encodeURIComponent(actionId)}`,
    {},
  )
  return parseRun(data)
}

export async function getRun(id: string): Promise<Run> {
  if (isMockForced()) {
    setResourceSource('run', 'mock')
    const run = await mockGetRun(id)
    if (run) return run
    throw new ApiError('运行记录不存在', 404)
  }

  try {
    const data = await api.get<unknown>(`/runs/${encodeURIComponent(id)}`)
    const run = parseRun(data)
    setResourceSource('run', 'api')
    return run
  } catch (error) {
    if (isAbortError(error)) throw error
    if (error instanceof ApiError && error.status === 404) {
      const mock = await mockGetRun(id)
      if (mock) {
        setResourceSource('run', 'mock')
        return mock
      }
    }
    if (!isNetworkError(error)) throw error
    const mock = await mockGetRun(id)
    if (!mock) throw new ApiError('运行记录不存在', 404)
    setResourceSource('run', 'mock')
    return mock
  }
}

export async function listRuns(filters: RunFilters = {}): Promise<Run[]> {
  if (isMockForced()) {
    setResourceSource('runs', 'mock')
    return mockListRuns(filters)
  }

  try {
    const data = await api.get<unknown>('/runs', {
      query: {
        app_id: filters.app_id,
        status: filters.status,
        date_from: filters.date_from,
        date_to: filters.date_to,
        limit: filters.limit,
      },
    })
    const runs = Array.isArray(data)
      ? z.array(RunSchema).parse(data)
      : RunsResponseSchema.parse(data).runs
    setResourceSource('runs', 'api')
    return runs
  } catch (error) {
    if (isAbortError(error) || !isNetworkError(error)) throw error
    setResourceSource('runs', 'mock')
    return mockListRuns(filters)
  }
}

export async function cancelRun(id: string): Promise<{ cancelled: boolean }> {
  if (isMockForced()) return mockCancelRun(id)
  try {
    const data = await api.post<unknown>(`/runs/${encodeURIComponent(id)}/cancel`, {})
    return z.looseObject({ cancelled: z.boolean() }).parse(data)
  } catch (error) {
    if (isAbortError(error) || !isNetworkError(error)) throw error
    return mockCancelRun(id)
  }
}

export async function clearRuns(): Promise<{ cleared: number }> {
  if (isMockForced()) return mockClearRuns()
  try {
    const data = await api.post<unknown>('/runs/clear', { confirm: true })
    const parsed = z
      .looseObject({
        cleared: z.number().optional(),
        deleted: z.number().optional(),
        kept_running: z.number().optional(),
      })
      .parse(data)
    return { cleared: parsed.cleared ?? parsed.deleted ?? 0 }
  } catch (error) {
    if (isAbortError(error) || !isNetworkError(error)) throw error
    return mockClearRuns()
  }
}

export async function openRunOutput(id: string): Promise<{ path: string }> {
  if (isMockForced()) return mockOpenOutput(id)
  try {
    const data = await api.post<unknown>(`/runs/${encodeURIComponent(id)}/open-output`, {})
    return z.looseObject({ path: z.string().default('') }).parse(data)
  } catch (error) {
    if (isAbortError(error) || !isNetworkError(error)) throw error
    return mockOpenOutput(id)
  }
}

export function artifactId(artifact: Artifact): string {
  return artifact.artifact_id ?? artifact.id ?? ''
}

export async function openArtifact(
  action: 'open' | 'reveal',
  id: string,
): Promise<{ ok: boolean }> {
  if (!id) throw new ApiError('缺少产物 ID', 400)
  if (isMockForced()) return mockOpenArtifact(action, id)
  try {
    const data = await api.post<unknown>(`/artifacts/${encodeURIComponent(id)}/${action}`, {})
    return z.looseObject({ ok: z.boolean().default(true) }).parse(data)
  } catch (error) {
    if (isAbortError(error) || !isNetworkError(error)) throw error
    return mockOpenArtifact(action, id)
  }
}

function streamUrl(id: string): string {
  const path = `${API_BASE}/runs/${encodeURIComponent(id)}/events`
  return new URL(path, window.location.origin).toString()
}

function parseEventBlock(block: string): RunStreamEvent | null {
  let event = 'message'
  const data: string[] = []
  for (const line of block.split(/\r?\n/)) {
    if (line.startsWith('event:')) event = line.slice(6).trim()
    if (line.startsWith('data:')) data.push(line.slice(5).trimStart())
  }
  if (data.length === 0) return null
  const raw = data.join('\n')
  let payload: unknown = raw
  try {
    payload = JSON.parse(raw)
  } catch {
    // SSE 也允许纯文本 data
  }
  return { event: event as RunStreamEvent['event'], data: payload }
}

/** 使用 fetch 读取 SSE，以便与普通接口一样携带 X-Tool-Web 请求头。 */
export async function subscribeRunEvents(
  id: string,
  signal: AbortSignal,
  onEvent: (event: RunStreamEvent) => void,
): Promise<void> {
  if (isMockForced()) throw new ApiError('mock 模式不支持 SSE', 0)
  let response: Response
  try {
    response = await fetch(streamUrl(id), {
      headers: { Accept: 'text/event-stream', 'Cache-Control': 'no-cache', 'X-Tool-Web': '1' },
      signal,
    })
  } catch (cause) {
    if (isAbortError(cause)) throw cause
    throw new ApiError('无法连接后端服务，请确认服务已启动', 0, cause)
  }
  if (!response.ok) {
    throw new ApiError(`日志连接失败 (${response.status})`, response.status)
  }
  const contentType = response.headers.get('content-type') ?? ''
  if (!contentType.toLowerCase().includes('text/event-stream')) {
    throw new ApiError('当前服务不支持实时日志流', 0)
  }
  if (!response.body) throw new ApiError('浏览器不支持流式日志', 0)

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  try {
    while (!signal.aborted) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n')
      let boundary = buffer.indexOf('\n\n')
      while (boundary >= 0) {
        const block = buffer.slice(0, boundary)
        buffer = buffer.slice(boundary + 2)
        const parsed = parseEventBlock(block)
        if (parsed) onEvent(parsed)
        boundary = buffer.indexOf('\n\n')
      }
    }
  } finally {
    reader.releaseLock()
  }
}
