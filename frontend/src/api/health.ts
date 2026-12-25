import { api } from './client'

export interface HealthResponse {
  status: string
  [key: string]: unknown
}

/** 后端健康检查：GET /health */
export function getHealth() {
  return api.get<HealthResponse>('/health')
}
