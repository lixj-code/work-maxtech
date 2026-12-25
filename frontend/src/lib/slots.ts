import type { SlotOption, SlotSpec } from '@/api/types'

export type SlotValues = Record<string, unknown>
export type SlotErrors = Record<string, string>

export interface NormalizedOption {
  label: string
  value: string | number | boolean
}

export function slotOptions(slot: SlotSpec): NormalizedOption[] {
  return slot.options.map((option: SlotOption) =>
    typeof option === 'string' ? { label: option, value: option } : option,
  )
}

export function isSlotFilled(value: unknown): boolean {
  if (value === null || value === undefined) return false
  if (typeof value === 'string') return value.trim().length > 0
  if (Array.isArray(value)) return value.length > 0
  return true
}

export function initialSlotValue(slot: SlotSpec): unknown {
  if (slot.default !== undefined && slot.default !== null) return slot.default
  if (slot.kind === 'switch') return false
  if (slot.kind === 'files') return []
  return ''
}

export function buildInitialInputs(slots: SlotSpec[]): SlotValues {
  return Object.fromEntries(slots.map((slot) => [slot.id, initialSlotValue(slot)]))
}

export function normalizeInputs(slots: SlotSpec[], values: SlotValues): SlotValues {
  return Object.fromEntries(
    slots.map((slot) => {
      const value = values[slot.id]
      if (slot.kind === 'files') {
        if (!isSlotFilled(value)) return [slot.id, []]
        if (typeof value === 'string') return [slot.id, splitLines(value)]
      }
      if (slot.kind === 'switch' && value === undefined) {
        return [slot.id, slot.default === undefined ? false : Boolean(slot.default)]
      }
      return [slot.id, value ?? initialSlotValue(slot)]
    }),
  )
}

function basename(path: string): string {
  return (
    path
      .replace(/[\\/]+$/, '')
      .split(/[\\/]/)
      .pop() ?? ''
  )
}

function globToRegExp(pattern: string): RegExp {
  const escaped = pattern
    .replace(/[.+^${}()|[\]\\]/g, '\\$&')
    .replace(/\*/g, '.*')
    .replace(/\?/g, '.')
  return new RegExp(`^${escaped}$`, 'i')
}

export function matchesPatterns(name: string, patterns: string[]): boolean {
  if (patterns.length === 0) return true
  const candidate = basename(name)
  return patterns.some((pattern) => globToRegExp(pattern).test(candidate))
}

function normalizeAccept(accept: string): string {
  return accept.trim().toLowerCase().replace(/^\*/, '')
}

export function matchesAccept(name: string, accept: string[]): boolean {
  if (accept.length === 0) return true
  const lower = basename(name).toLowerCase()
  return accept.some((item) => {
    const normalized = normalizeAccept(item)
    return normalized.startsWith('.')
      ? lower.endsWith(normalized)
      : lower.endsWith(`.${normalized}`)
  })
}

export function fileAcceptError(slot: SlotSpec, name: string): string | null {
  if (!matchesAccept(name, slot.accept)) {
    const extension = basename(name)
      .match(/(\.[^.]+)$/)?.[1]
      ?.toLowerCase()
    return `只支持 ${slot.accept.join(' / ')} 文件,这个文件是 ${extension || '(无扩展名)'}`
  }
  if (!matchesPatterns(name, slot.patterns)) {
    return `文件名需匹配：${slot.patterns.join('、')}`
  }
  return null
}

function splitLines(value: string): string[] {
  return value
    .split(/\r?\n/)
    .map((item) => item.trim())
    .filter(Boolean)
}

function stringList(value: unknown): string[] {
  if (Array.isArray(value)) return value.map(String).filter(Boolean)
  if (typeof value === 'string') return splitLines(value)
  return []
}

function pathList(value: unknown, multiLine = false): string[] {
  if (Array.isArray(value)) return value.map(String).filter(Boolean)
  if (typeof value === 'string') {
    return multiLine ? splitLines(value) : value.trim() ? [value.trim()] : []
  }
  return []
}

function requiredMessage(slot: SlotSpec): string {
  return `请先选择「${slot.label}」`
}

function hasAlternative(slot: SlotSpec, values: SlotValues): boolean {
  return slot.alternatives.some((id) => isSlotFilled(values[id]))
}

function looksLikeDirectory(path: string): boolean {
  if (/[\\/]$/.test(path)) return true
  const name = basename(path)
  return name.length > 0 && !name.includes('.')
}

function validateNumber(slot: SlotSpec, value: unknown): string | null {
  if (!isSlotFilled(value)) return null
  const number = Number(value)
  if (!Number.isFinite(number)) return `「${slot.label}」需要填写数字`
  if (slot.min !== null && slot.min !== undefined && number < slot.min) {
    return `「${slot.label}」不能小于 ${slot.min}`
  }
  if (slot.max !== null && slot.max !== undefined && number > slot.max) {
    return `「${slot.label}」不能大于 ${slot.max}`
  }
  if (slot.step && slot.step > 0) {
    const base = slot.min ?? 0
    const steps = (number - base) / slot.step
    if (Math.abs(steps - Math.round(steps)) > 1e-8) {
      return `「${slot.label}」需按 ${slot.step} 递增`
    }
  }
  return null
}

function validateFileList(slot: SlotSpec, value: unknown): string | null {
  const items = pathList(value, slot.kind === 'files')
  if (items.length === 0) return null
  if (items.some((item) => item.startsWith('upload:'))) return null
  const countIsFileCount = slot.kind === 'file' || slot.kind === 'files'
  if (countIsFileCount && !slot.multiple && items.length > 1) {
    return `「${slot.label}」只能选择一个文件`
  }
  if (
    countIsFileCount &&
    slot.min_files !== null &&
    slot.min_files !== undefined &&
    items.length < slot.min_files
  ) {
    return `「${slot.label}」至少需要 ${slot.min_files} 个文件`
  }
  if (
    countIsFileCount &&
    slot.max_files !== null &&
    slot.max_files !== undefined &&
    items.length > slot.max_files
  ) {
    return `「${slot.label}」最多只能选择 ${slot.max_files} 个文件`
  }
  for (const item of items) {
    if (item.startsWith('upload:')) continue
    if (looksLikeDirectory(item)) {
      return `「${slot.label}」需要一个文件,不是文件夹`
    }
    const error = fileAcceptError(slot, item)
    if (error) return error
  }
  return null
}

export function validateSlots(slots: SlotSpec[], values: SlotValues): SlotErrors {
  const errors: SlotErrors = {}
  for (const slot of slots) {
    const value = values[slot.id]
    const missing = !isSlotFilled(value)

    if (slot.required && missing) {
      if (slot.alternatives.length > 0 && hasAlternative(slot, values)) continue
      errors[slot.id] = requiredMessage(slot)
      continue
    }

    if (slot.kind === 'number') {
      const error = validateNumber(slot, value)
      if (error) errors[slot.id] = error
      continue
    }

    if (slot.kind === 'select' && !missing) {
      const options = slotOptions(slot)
      if (options.length > 0 && !options.some((option) => String(option.value) === String(value))) {
        errors[slot.id] = `「${slot.label}」不是有效选项`
      }
      continue
    }

    if (slot.kind === 'file' || slot.kind === 'files' || slot.kind === 'folder') {
      const items = pathList(value, slot.kind === 'files')
      if (slot.kind === 'folder' && items.some((item) => !looksLikeDirectory(item))) {
        errors[slot.id] = `「${slot.label}」需要一个文件夹`
        continue
      }
      if (slot.kind !== 'folder') {
        const error = validateFileList(slot, value)
        if (error) errors[slot.id] = error
      }
    }
  }
  return errors
}

export function validateSelectedFiles(slot: SlotSpec, files: File[]): string | null {
  if (slot.required && files.length === 0) return requiredMessage(slot)
  if (slot.kind === 'folder') return null
  const isDirectoryPick =
    files.length > 0 &&
    files.every((file) => (file as File & { webkitRelativePath?: string }).webkitRelativePath)
  if (isDirectoryPick) return null
  if (!slot.multiple && files.length > 1) {
    return `「${slot.label}」只能选择一个文件`
  }
  if (slot.min_files !== null && slot.min_files !== undefined && files.length < slot.min_files) {
    return `「${slot.label}」至少需要 ${slot.min_files} 个文件`
  }
  if (slot.max_files !== null && slot.max_files !== undefined && files.length > slot.max_files) {
    return `「${slot.label}」最多只能选择 ${slot.max_files} 个文件`
  }
  for (const file of files) {
    const error = fileAcceptError(slot, file.name)
    if (error) return error
  }
  return null
}

export function effectiveMode(slot: SlotSpec): string {
  const first = slot.input_modes[0]
  if (first) return first
  if (slot.kind === 'file' || slot.kind === 'files' || slot.kind === 'folder') return 'upload'
  return 'direct'
}

export function modeLabel(mode: string): string {
  if (mode === 'path') return '本机路径'
  if (mode === 'upload_folder') return '上传文件夹'
  if (mode === 'upload_files' || mode === 'upload') return '上传文件'
  return mode
}

export function stringValue(value: unknown): string {
  return value === null || value === undefined ? '' : String(value)
}

export function listValue(value: unknown): string[] {
  return stringList(value)
}
