import { useEffect, useRef, useState } from 'react'
import { FileUp, FolderOpen, LoaderCircle, Upload, X } from 'lucide-react'

import { deleteUpload, uploadFiles } from '@/api/uploads'
import type { SlotSpec } from '@/api/types'
import { FsBrowserDialog } from '@/components/FsBrowserDialog'
import { HintBadge } from '@/components/HintBadge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  effectiveMode,
  listValue,
  modeLabel,
  slotOptions,
  stringValue,
  validateSelectedFiles,
} from '@/lib/slots'

export interface SlotFieldProps {
  appId: string
  slot: SlotSpec
  value: unknown
  error?: string
  onChange: (value: unknown) => void
  onError: (message: string | null) => void
}

export function SlotField({ appId, slot, value, error, onChange, onError }: SlotFieldProps) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [mode, setMode] = useState(() => effectiveMode(slot))
  const [uploading, setUploading] = useState(false)
  const [uploadedLabel, setUploadedLabel] = useState('')
  const [browserOpen, setBrowserOpen] = useState(false)
  const checked = Boolean(value)

  useEffect(() => {
    const input = inputRef.current
    if (!input) return
    if (mode === 'upload_folder') {
      input.setAttribute('webkitdirectory', '')
      input.setAttribute('directory', '')
    } else {
      input.removeAttribute('webkitdirectory')
      input.removeAttribute('directory')
    }
  }, [mode])

  const options = slotOptions(slot)
  const pathLike = slot.kind === 'file' || slot.kind === 'files' || slot.kind === 'folder'
  const isUploadMode = pathLike && !['path', 'direct'].includes(mode)
  const isDirUpload =
    isUploadMode && (mode === 'upload_folder' || (slot.kind === 'folder' && mode === 'upload'))
  const allowsMultiple = !isDirUpload && (slot.kind === 'files' || slot.multiple)
  const fileListText = Array.isArray(value) ? listValue(value).join('\n') : stringValue(value)

  const changeMode = (next: string) => {
    setMode(next)
    setUploadedLabel('')
    onError(null)
    onChange(slot.kind === 'files' ? [] : '')
  }

  const handleFiles = async (fileList: FileList | null) => {
    const files = fileList ? Array.from(fileList) : []
    if (files.length === 0) return
    const selectionError = validateSelectedFiles(slot, files)
    if (selectionError) {
      onError(selectionError)
      if (inputRef.current) inputRef.current.value = ''
      return
    }
    setUploading(true)
    onError(null)
    try {
      const response = await uploadFiles(files, appId, slot.id)
      const uploadId =
        response.upload_id ??
        response.id ??
        response.uploads?.[0]?.upload_id ??
        response.uploads?.[0]?.id
      if (!uploadId) throw new Error('上传成功但未返回上传 ID')
      onChange(`upload:${uploadId}`)
      const names = response.files?.map((file) => file.name) ?? files.map((file) => file.name)
      setUploadedLabel(
        names.length <= 2
          ? names.join('、')
          : `${names.slice(0, 2).join('、')} 等 ${names.length} 个文件`,
      )
    } catch (uploadError) {
      onError(uploadError instanceof Error ? uploadError.message : '上传失败')
    } finally {
      setUploading(false)
      if (inputRef.current) inputRef.current.value = ''
    }
  }

  const clearUpload = () => {
    const token = stringValue(value)
    if (token.startsWith('upload:')) void deleteUpload(token.slice(7)).catch(() => undefined)
    setUploadedLabel('')
    onError(null)
    onChange(slot.kind === 'files' ? [] : '')
  }

  const hasRules =
    slot.patterns.length > 0 ||
    slot.accept.length > 0 ||
    (slot.min_files !== null && slot.min_files !== undefined) ||
    (slot.max_files !== null && slot.max_files !== undefined)

  const label = (
    <div className="mb-1.5 flex items-start justify-between gap-2">
      <div className="flex items-center gap-1.5">
        <label htmlFor={`slot-${slot.id}`} className="text-sm font-medium text-ink">
          {slot.label}
          {slot.required && <span className="ml-0.5 text-danger">*</span>}
        </label>
        {(slot.hint || hasRules) && (
          <HintBadge
            label={`${slot.label}填写说明`}
            content={
              <div className="space-y-1">
                {slot.hint && <p>{slot.hint}</p>}
                {slot.patterns.length > 0 && <p>匹配：{slot.patterns.join(' / ')}</p>}
                {slot.accept.length > 0 && <p>支持格式：{slot.accept.join(' / ')}</p>}
                {slot.min_files !== null && slot.min_files !== undefined && (
                  <p>最少文件数：{slot.min_files} 个</p>
                )}
                {slot.max_files !== null && slot.max_files !== undefined && (
                  <p>最多文件数：{slot.max_files} 个</p>
                )}
              </div>
            }
          />
        )}
      </div>
      {slot.alternatives.length > 0 && (
        <span className="shrink-0 rounded bg-canvas px-1.5 py-0.5 text-2xs text-ink-3">
          可替代 {slot.alternatives.join(' / ')}
        </span>
      )}
    </div>
  )

  return (
    <div className="space-y-1.5">
      {label}

      {slot.kind === 'switch' ? (
        <button
          id={`slot-${slot.id}`}
          type="button"
          role="switch"
          aria-checked={checked}
          onClick={() => {
            onError(null)
            onChange(!checked)
          }}
          className="flex w-full items-center justify-between rounded-lg border border-hairline bg-white px-3 py-2 text-sm hover:border-line"
        >
          <span>{checked ? '已开启' : '已关闭'}</span>
          <span
            className={`relative h-5 w-9 rounded-full transition-colors ${checked ? 'bg-brand' : 'bg-line'}`}
          >
            <span
              className={`absolute top-0.5 size-4 rounded-full bg-white shadow transition-transform ${checked ? 'translate-x-4.5' : 'translate-x-0.5'}`}
            />
          </span>
        </button>
      ) : slot.kind === 'select' ? (
        <select
          id={`slot-${slot.id}`}
          value={stringValue(value)}
          onChange={(event) => {
            onError(null)
            const selected = options.find((option) => String(option.value) === event.target.value)
            onChange(selected?.value ?? event.target.value)
          }}
          className="h-8 w-full rounded-lg border border-input bg-white px-2.5 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
        >
          <option value="">{slot.placeholder || `请选择${slot.label}`}</option>
          {options.map((option) => (
            <option key={String(option.value)} value={String(option.value)}>
              {option.label}
            </option>
          ))}
        </select>
      ) : slot.kind === 'text' ? (
        <textarea
          id={`slot-${slot.id}`}
          value={stringValue(value)}
          placeholder={slot.placeholder ?? ''}
          rows={2}
          onChange={(event) => {
            onError(null)
            onChange(event.target.value)
          }}
          className="w-full resize-y rounded-lg border border-input bg-white px-2.5 py-2 text-sm outline-none placeholder:text-ink-3 focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
        />
      ) : slot.kind === 'number' ? (
        <Input
          id={`slot-${slot.id}`}
          type="number"
          value={stringValue(value)}
          placeholder={slot.placeholder ?? ''}
          min={slot.min ?? undefined}
          max={slot.max ?? undefined}
          step={slot.step ?? undefined}
          onChange={(event) => {
            onError(null)
            onChange(event.target.value === '' ? '' : Number(event.target.value))
          }}
        />
      ) : pathLike ? (
        <div className="space-y-2">
          {slot.input_modes.length > 1 && (
            <div className="inline-flex rounded-lg bg-canvas p-0.5">
              {slot.input_modes.map((item) => (
                <button
                  key={item}
                  type="button"
                  onClick={() => changeMode(item)}
                  className={`rounded-md px-2.5 py-1 text-2xs ${mode === item ? 'bg-white font-medium text-ink shadow-sm' : 'text-ink-3'}`}
                >
                  {modeLabel(item)}
                </button>
              ))}
            </div>
          )}

          {isUploadMode ? (
            <>
              <input
                ref={inputRef}
                id={`slot-${slot.id}`}
                type="file"
                className="hidden"
                accept={slot.accept.length > 0 ? slot.accept.join(',') : undefined}
                multiple={allowsMultiple}
                onChange={(event) => void handleFiles(event.target.files)}
              />
              {value ? (
                <div className="flex items-center gap-2 rounded-lg border border-brand-line bg-brand-soft px-3 py-2 text-sm">
                  <Upload className="size-4 shrink-0 text-brand" />
                  <span className="min-w-0 flex-1 truncate">
                    {uploadedLabel ||
                      (stringValue(value).startsWith('upload:')
                        ? '文件已上传，可开始预检'
                        : stringValue(value))}
                  </span>
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    onClick={clearUpload}
                    aria-label="移除文件"
                  >
                    <X />
                  </Button>
                </div>
              ) : (
                <Button
                  type="button"
                  variant="outline"
                  className="w-full justify-start border-dashed"
                  disabled={uploading}
                  onClick={() => inputRef.current?.click()}
                >
                  {uploading ? <LoaderCircle className="animate-spin" /> : <FileUp />}
                  {uploading
                    ? '正在上传…'
                    : isDirUpload
                      ? '选择并上传文件夹'
                      : allowsMultiple
                        ? '选择并上传文件（可多选）'
                        : '选择并上传文件'}
                </Button>
              )}
            </>
          ) : slot.kind === 'folder' ? (
            <div className="flex gap-2">
              <Input
                id={`slot-${slot.id}`}
                value={stringValue(value)}
                placeholder={slot.placeholder ?? '输入本机文件夹路径'}
                onChange={(event) => {
                  onError(null)
                  onChange(event.target.value)
                }}
              />
              <Button type="button" variant="outline" onClick={() => setBrowserOpen(true)}>
                <FolderOpen />
                浏览
              </Button>
            </div>
          ) : slot.kind === 'files' ? (
            <div className="flex items-start gap-2">
              <textarea
                id={`slot-${slot.id}`}
                rows={3}
                value={fileListText}
                placeholder={slot.placeholder ?? '每行填写一个本机文件路径'}
                onChange={(event) => {
                  onError(null)
                  onChange(event.target.value)
                }}
                className="min-w-0 flex-1 resize-y rounded-lg border border-input bg-white px-2.5 py-2 font-mono text-xs outline-none placeholder:text-ink-3 focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
              />
              <Button type="button" variant="outline" onClick={() => setBrowserOpen(true)}>
                <FolderOpen />
                浏览
              </Button>
            </div>
          ) : (
            <div className="flex gap-2">
              <Input
                id={`slot-${slot.id}`}
                value={stringValue(value)}
                placeholder={slot.placeholder ?? '输入本机文件路径'}
                onChange={(event) => {
                  onError(null)
                  onChange(event.target.value)
                }}
              />
              <Button type="button" variant="outline" onClick={() => setBrowserOpen(true)}>
                <FolderOpen />
                浏览
              </Button>
            </div>
          )}
        </div>
      ) : (
        <Input
          id={`slot-${slot.id}`}
          value={stringValue(value)}
          placeholder={slot.placeholder ?? ''}
          onChange={(event) => {
            onError(null)
            onChange(event.target.value)
          }}
        />
      )}

      {error && (
        <p role="alert" className="text-xs text-danger">
          {error}
        </p>
      )}

      <FsBrowserDialog
        open={browserOpen}
        onOpenChange={setBrowserOpen}
        mode={slot.kind === 'folder' ? 'directory' : slot.kind === 'files' ? 'files' : 'file'}
        initialPath={
          slot.kind === 'files'
            ? listValue(value)[0] || undefined
            : stringValue(value) && !stringValue(value).startsWith('upload:')
              ? stringValue(value)
              : undefined
        }
        onSelect={(paths) => {
          onError(null)
          onChange(slot.kind === 'files' ? paths : (paths[0] ?? ''))
        }}
      />
    </div>
  )
}
