/**
 * 轻量 fetch 封装。
 *
 * - baseURL 读取 VITE_API_BASE，未配置时默认 `/api`（开发环境由 Vite 代理原样转发到 8000）；
 * - 所有请求统一带 `X-Tool-Web: 1`（GET 也带，后端会忽略多余的头）；
 * - 错误文案沿用老前端 api.js 口径：`data.error.message || 请求失败 (状态码)`。
 */

const DEFAULT_API_BASE = '/api'

export const API_BASE = (import.meta.env.VITE_API_BASE || DEFAULT_API_BASE).replace(/\/+$/, '')

export class ApiError extends Error {
  readonly status: number
  readonly data: unknown

  constructor(message: string, status: number, data?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.data = data
  }

  get code(): string | null {
    if (typeof this.data !== 'object' || this.data === null) return null
    const error = (this.data as { error?: unknown }).error
    if (typeof error !== 'object' || error === null) return null
    const code = (error as { code?: unknown }).code
    return typeof code === 'string' ? code : null
  }
}

export type QueryValue = string | number | boolean | null | undefined

export interface RequestOptions extends Omit<RequestInit, 'body'> {
  /** JSON 请求体（FormData / URLSearchParams / string 会原样发送） */
  body?: unknown
  /** URL 查询参数，值为 undefined / null 的项会被忽略 */
  query?: Record<string, QueryValue>
}

function buildUrl(path: string, query?: Record<string, QueryValue>): string {
  const isAbsolute = /^https?:\/\//i.test(path)
  const normalizedPath = isAbsolute ? path : path.startsWith('/') ? path : `/${path}`
  const raw = isAbsolute ? normalizedPath : `${API_BASE}${normalizedPath}`
  const url = new URL(raw, window.location.origin)

  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined && value !== null) {
        url.searchParams.set(key, String(value))
      }
    }
  }

  // 相对 baseURL 时返回同源相对路径；绝对 baseURL 时返回完整地址
  return isAbsolute || /^https?:\/\//i.test(API_BASE)
    ? url.toString()
    : `${url.pathname}${url.search}`
}

function extractErrorMessage(data: unknown, status: number): string {
  if (typeof data === 'object' && data !== null) {
    const error = (data as { error?: unknown }).error
    if (typeof error === 'object' && error !== null) {
      const message = (error as { message?: unknown }).message
      if (typeof message === 'string' && message.trim()) return message
    }
  }
  return `请求失败 (${status})`
}

async function parseResponse(response: Response): Promise<unknown> {
  if (response.status === 204) return undefined

  const text = await response.text()
  if (!text) return undefined

  try {
    return JSON.parse(text)
  } catch {
    return text
  }
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { body, query, headers, ...init } = options

  const finalHeaders = new Headers(headers)
  finalHeaders.set('Accept', 'application/json')
  // 老前端所有请求都带 X-Tool-Web: 1；写操作后端会校验该头，GET 带上无副作用
  if (!finalHeaders.has('X-Tool-Web')) finalHeaders.set('X-Tool-Web', '1')

  let finalBody: BodyInit | undefined
  if (body !== undefined) {
    if (body instanceof FormData || body instanceof URLSearchParams || typeof body === 'string') {
      finalBody = body
    } else {
      finalHeaders.set('Content-Type', 'application/json')
      finalBody = JSON.stringify(body)
    }
  }

  let response: Response
  try {
    response = await fetch(buildUrl(path, query), {
      ...init,
      headers: finalHeaders,
      body: finalBody,
    })
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === 'AbortError') throw cause
    throw new ApiError('无法连接后端服务，请确认服务已启动', 0, cause)
  }

  const data = await parseResponse(response)

  if (!response.ok) {
    throw new ApiError(extractErrorMessage(data, response.status), response.status, data)
  }

  return data as T
}

export const api = {
  get: <T>(path: string, options?: Omit<RequestOptions, 'method' | 'body'>) =>
    request<T>(path, { ...options, method: 'GET' }),
  post: <T>(path: string, body?: unknown, options?: Omit<RequestOptions, 'method' | 'body'>) =>
    request<T>(path, { ...options, method: 'POST', body }),
  put: <T>(path: string, body?: unknown, options?: Omit<RequestOptions, 'method' | 'body'>) =>
    request<T>(path, { ...options, method: 'PUT', body }),
  patch: <T>(path: string, body?: unknown, options?: Omit<RequestOptions, 'method' | 'body'>) =>
    request<T>(path, { ...options, method: 'PATCH', body }),
  delete: <T>(path: string, options?: Omit<RequestOptions, 'method' | 'body'>) =>
    request<T>(path, { ...options, method: 'DELETE' }),
}
