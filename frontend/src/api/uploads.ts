import { ApiError, api } from './client'
import { mockDeleteUpload, mockUpload } from './mock'
import { isMockForced } from './source'
import { UploadResponseSchema } from './types'
import type { UploadResponse } from './types'

function fileSize(file: File): number {
  return file.size
}

export async function uploadFiles(
  files: File[],
  appId: string,
  slotId: string,
): Promise<UploadResponse> {
  if (isMockForced()) {
    return mockUpload(
      files.map((file) => ({
        name: file.name,
        relPath: (file as File & { webkitRelativePath?: string }).webkitRelativePath || file.name,
        size: fileSize(file),
      })),
      appId,
      slotId,
    )
  }

  const form = new FormData()
  for (const file of files) form.append('files', file, file.name)
  form.append('slot_id', slotId)
  form.append('app_id', appId)
  form.append(
    'rel_paths',
    JSON.stringify(
      files.map(
        (file) => (file as File & { webkitRelativePath?: string }).webkitRelativePath || file.name,
      ),
    ),
  )
  try {
    return UploadResponseSchema.parse(await api.post<unknown>('/uploads', form))
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 0)) throw error
    return mockUpload(
      files.map((file) => ({
        name: file.name,
        relPath: (file as File & { webkitRelativePath?: string }).webkitRelativePath || file.name,
        size: file.size,
      })),
      appId,
      slotId,
    )
  }
}

export async function deleteUpload(id: string): Promise<void> {
  if (isMockForced()) return mockDeleteUpload()
  try {
    await api.delete<unknown>(`/uploads/${encodeURIComponent(id)}`)
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 0)) throw error
  }
}
