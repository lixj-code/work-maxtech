import { ApiError, api } from './client'
import { mockGetDoc } from './mock'
import { isMockForced, setResourceSource } from './source'
import { DocContentSchema } from './types'
import type { DocContent } from './types'

export async function getDoc(id: string): Promise<DocContent | null> {
  if (isMockForced()) {
    setResourceSource('doc', 'mock')
    return mockGetDoc(id)
  }
  try {
    const data = await api.get<unknown>(`/docs/${encodeURIComponent(id)}`)
    setResourceSource('doc', 'api')
    return DocContentSchema.parse(data)
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) {
      setResourceSource('doc', 'api')
      return null
    }
    if (!(error instanceof ApiError) || error.status !== 0) throw error
    setResourceSource('doc', 'mock')
    return mockGetDoc(id)
  }
}
