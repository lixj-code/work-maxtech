import { ApiError, api } from './client'
import { mockInputScan } from './mock'
import { isMockForced, setResourceSource } from './source'
import { InputScanSchema } from './types'
import type { InputScan } from './types'

/** 扫描设置页工作目录下该应用的输入子目录，返回匹配文件与数据源就绪状态。 */
export async function scanAppInput(appId: string): Promise<InputScan> {
  if (isMockForced()) {
    setResourceSource('input-scan', 'mock')
    return mockInputScan(appId)
  }
  try {
    const data = await api.get<unknown>(`/apps/${encodeURIComponent(appId)}/input-scan`)
    setResourceSource('input-scan', 'api')
    return InputScanSchema.parse(data)
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    if (!(error instanceof ApiError && error.status === 0)) throw error
    setResourceSource('input-scan', 'mock')
    return mockInputScan(appId)
  }
}
