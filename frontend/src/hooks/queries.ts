import { useEffect } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'

import { getApp, getApps, getConfig, getHealth } from '@/api/apps'
import { getDoc } from '@/api/docs'
import { getRun, subscribeRunEvents, type RunStreamEvent } from '@/api/runs'
import { scanAppInput } from '@/api/scan'
import { RunLogSchema, RunSchema, RunStageSchema } from '@/api/types'
import type { Artifact, Run, RunLog, RunStage } from '@/api/types'
import { getWorkspace } from '@/api/workspace'

export const queryKeys = {
  apps: ['apps'] as const,
  app: (id: string) => ['app', id] as const,
  config: ['config'] as const,
  health: ['health'] as const,
  workspace: ['workspace'] as const,
  inputScan: (id: string) => ['input-scan', id] as const,
  run: (id: string) => ['run', id] as const,
  runs: (filters?: Record<string, unknown>) => ['runs', filters ?? {}] as const,
  doc: (id: string) => ['doc', id] as const,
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

export function useWorkspace() {
  return useQuery({ queryKey: queryKeys.workspace, queryFn: getWorkspace })
}

export function useInputScan(id: string | undefined, enabled = true) {
  return useQuery({
    queryKey: queryKeys.inputScan(id ?? ''),
    queryFn: () => scanAppInput(id ?? ''),
    enabled: Boolean(id) && enabled,
  })
}

export function useRun(id: string | null | undefined) {
  return useQuery({
    queryKey: queryKeys.run(id ?? ''),
    queryFn: () => getRun(id ?? ''),
    enabled: Boolean(id),
  })
}

export function useDoc(id: string | undefined) {
  return useQuery({
    queryKey: queryKeys.doc(id ?? ''),
    queryFn: () => getDoc(id ?? ''),
    enabled: Boolean(id),
    retry: false,
  })
}

function terminalStatus(status: string): boolean {
  return ['succeeded', 'failed', 'canceled', 'cancelled'].includes(status)
}

function appendUniqueLog(logs: RunLog[], log: RunLog): RunLog[] {
  const index = log.seq === undefined ? -1 : logs.findIndex((item) => item.seq === log.seq)
  if (index >= 0) {
    const next = [...logs]
    next[index] = { ...next[index], ...log }
    return next
  }
  if (logs.some((item) => item.seq === log.seq && item.text === log.text)) return logs
  return [...logs, log]
}

function mergeEvent(run: Run, streamEvent: RunStreamEvent): Run {
  const { event, data } = streamEvent
  if (typeof data === 'object' && data !== null && 'run_id' in data) {
    const parsed = RunSchema.safeParse(data)
    if (parsed.success) return { ...parsed.data, actions: parsed.data.actions ?? run.actions }
  }
  if (event === 'progress' && typeof data === 'object' && data !== null) {
    return { ...run, progress: { ...run.progress, ...(data as Run['progress']) } }
  }
  if (event === 'stage' && typeof data === 'object' && data !== null) {
    const payload = data as { stage?: unknown; id?: unknown }
    const raw = payload.stage ?? payload
    const parsed = RunStageSchema.safeParse(raw)
    if (!parsed.success) return run
    const stage: RunStage = parsed.data
    const stages = [...(run.stages ?? [])]
    const index = stages.findIndex((item) => item.id === stage.id)
    if (index >= 0) stages[index] = { ...stages[index], ...stage }
    else stages.push(stage)
    return { ...run, stages }
  }
  if (event === 'log' && typeof data === 'object' && data !== null) {
    const payload = data as { log?: unknown; text?: unknown; message?: unknown }
    const raw = payload.log ?? payload
    const parsed = RunLogSchema.safeParse(raw)
    if (parsed.success) return { ...run, logs: appendUniqueLog(run.logs ?? [], parsed.data) }
    if (typeof payload.text === 'string' || typeof payload.message === 'string') {
      const text = String(payload.text ?? payload.message)
      return {
        ...run,
        logs: appendUniqueLog(run.logs ?? [], { level: 'info', text }),
      }
    }
  }
  if (event === 'artifact' && typeof data === 'object' && data !== null) {
    const payload = data as { artifact?: Artifact }
    const artifact = payload.artifact ?? (data as Artifact)
    const artifacts = [...(run.artifacts ?? [])]
    const id = artifact.artifact_id ?? artifact.id
    if (!artifacts.some((item) => (item.artifact_id ?? item.id) === id)) artifacts.push(artifact)
    return { ...run, artifacts, artifact_count: artifacts.length }
  }
  if (event === 'warnings' && Array.isArray(data)) {
    return { ...run, warnings: data }
  }
  if (event === 'summary') {
    return { ...run, summary: (data as { summary?: unknown })?.summary ?? data }
  }
  if (event === 'error' && typeof data === 'object' && data !== null) {
    const payload = data as { error?: unknown; message?: unknown }
    return {
      ...run,
      status: 'failed',
      error: (payload.error as Run['error']) ?? {
        message: typeof payload.message === 'string' ? payload.message : '处理失败',
      },
    }
  }
  if (event === 'done') {
    const payload = typeof data === 'object' && data !== null ? (data as { status?: string }) : {}
    return { ...run, status: payload.status ?? 'succeeded' }
  }
  return run
}

function applyStreamEvent(
  queryClient: ReturnType<typeof useQueryClient>,
  id: string,
  streamEvent: RunStreamEvent,
): Run | undefined {
  const current = queryClient.getQueryData<Run>(queryKeys.run(id))
  if (!current) return undefined
  const next = mergeEvent(current, streamEvent)
  queryClient.setQueryData(queryKeys.run(id), next)
  return next
}

/** 有 run_id 即恢复：优先 SSE，断线或服务不支持时退化为轮询真实接口。 */
export function useRunStream(id: string | null | undefined) {
  const queryClient = useQueryClient()
  const query = useRun(id)
  const status = query.data?.status ?? ''
  const shouldStream = Boolean(id) && !terminalStatus(status)

  useEffect(() => {
    if (!id || !shouldStream) return
    let cancelled = false
    let timer: ReturnType<typeof setTimeout> | undefined
    const controller = new AbortController()

    const refresh = async () => {
      try {
        const next = await getRun(id)
        if (!cancelled) queryClient.setQueryData(queryKeys.run(id), next)
        return next
      } catch {
        return undefined
      }
    }

    const poll = async () => {
      if (cancelled) return
      const next = await refresh()
      if (cancelled) return
      if (!next || terminalStatus(next.status)) return
      timer = setTimeout(poll, 700)
    }

    subscribeRunEvents(id, controller.signal, (event) => {
      const next = applyStreamEvent(queryClient, id, event)
      if (event.event === 'done' || (next && terminalStatus(next.status))) {
        controller.abort()
        void refresh()
      }
    })
      .then(() => {
        if (!cancelled) {
          void refresh().then((next) => {
            if (!cancelled && next && !terminalStatus(next.status)) {
              timer = setTimeout(poll, 700)
            }
          })
        }
      })
      .catch((error: unknown) => {
        if (cancelled || (error instanceof DOMException && error.name === 'AbortError')) return
        void refresh().then((next) => {
          if (!cancelled && next && !terminalStatus(next.status)) {
            timer = setTimeout(poll, 700)
          }
        })
      })

    return () => {
      cancelled = true
      controller.abort()
      if (timer) clearTimeout(timer)
    }
  }, [id, shouldStream, queryClient])

  return query
}
