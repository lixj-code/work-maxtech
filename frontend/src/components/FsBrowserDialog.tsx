import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ChevronLeft, FileText, Folder, FolderOpen, X } from 'lucide-react'

import { listFs } from '@/api/workspace'
import { Button } from '@/components/ui/button'
import { fmtBytes, joinPath } from '@/lib/format'
import { cn } from 'cn'

type Entry = {
  name: string
  path: string
  isDir: boolean
  size?: number
}

function resolvePath(base: string, raw: string): string {
  if (!raw) return base
  if (/^[a-zA-Z]:[\\/]/.test(raw) || /^[\\/]{2}/.test(raw) || raw.startsWith('/')) return raw
  return joinPath(base, raw)
}

function dirname(path: string): string {
  const trimmed = path.replace(/[\\/]+$/, '')
  const index = Math.max(trimmed.lastIndexOf('\\'), trimmed.lastIndexOf('/'))
  if (index <= 0) return ''
  if (index === 2 && /^[a-zA-Z]:/.test(trimmed)) return trimmed.slice(0, 3)
  return trimmed.slice(0, index)
}

function startDirectory(mode: 'directory' | 'file' | 'files', initialPath?: string): string {
  if (!initialPath) return ''
  if (mode === 'directory') return initialPath
  const name =
    initialPath
      .replace(/[\\/]+$/, '')
      .split(/[\\/]/)
      .pop() ?? ''
  if (/[\\/]$/.test(initialPath) || !name.includes('.')) return initialPath
  return dirname(initialPath)
}

function normalizeEntries(data: Awaited<ReturnType<typeof listFs>>): Entry[] {
  const base = data.path
  const fromArrays = [
    ...data.dirs.map((entry) => ({ entry, isDir: true })),
    ...data.files.map((entry) => ({ entry, isDir: false })),
  ].map(({ entry, isDir }) => {
    if (typeof entry === 'string') return { name: entry, path: resolvePath(base, entry), isDir }
    return {
      name: entry.name,
      path: resolvePath(base, entry.path ?? entry.name),
      isDir: entry.is_dir ?? isDir,
      size: entry.size ?? entry.size_bytes,
    }
  })
  if (fromArrays.length > 0) return fromArrays
  return (data.entries ?? []).map((entry) =>
    typeof entry === 'string'
      ? { name: entry, path: resolvePath(base, entry), isDir: false }
      : {
          name: entry.name,
          path: resolvePath(base, entry.path ?? entry.name),
          isDir: entry.is_dir ?? false,
          size: entry.size ?? entry.size_bytes,
        },
  )
}

export interface FsBrowserDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  mode?: 'directory' | 'file' | 'files'
  initialPath?: string
  onSelect: (paths: string[]) => void
}

export function FsBrowserDialog({
  open,
  onOpenChange,
  mode = 'directory',
  initialPath,
  onSelect,
}: FsBrowserDialogProps) {
  const [path, setPath] = useState(initialPath ?? '')
  const [selected, setSelected] = useState<string[]>([])

  useEffect(() => {
    if (open) {
      setPath(startDirectory(mode, initialPath))
      setSelected([])
    }
  }, [initialPath, mode, open])

  const query = useQuery({
    queryKey: ['fs-list', path],
    queryFn: () => listFs(path || undefined),
    enabled: open,
  })
  const currentPath = query.data?.path || path
  const entries = query.data ? normalizeEntries(query.data) : []
  const isDirectoryMode = mode === 'directory'

  const enter = (entry: Entry) => {
    if (entry.isDir) {
      setPath(entry.path)
      return
    }
    if (isDirectoryMode) return
    setSelected((current) =>
      mode === 'files'
        ? current.includes(entry.path)
          ? current.filter((item) => item !== entry.path)
          : [...current, entry.path]
        : [entry.path],
    )
  }

  const confirm = () => {
    if (isDirectoryMode) onSelect([currentPath].filter(Boolean))
    else if (selected.length > 0) onSelect(selected)
    onOpenChange(false)
  }

  if (!open) return null

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/25 p-4">
      <div
        role="dialog"
        aria-modal="true"
        aria-label="选择本机路径"
        className="surface-card flex max-h-[78vh] w-full max-w-2xl flex-col overflow-hidden"
      >
        <div className="flex items-center gap-2 border-b border-hairline px-4 py-3">
          <FolderOpen className="size-4 text-brand" />
          <div className="min-w-0 flex-1">
            <div className="text-sm font-semibold">
              选择{mode === 'directory' ? '文件夹' : '文件'}
            </div>
            <div className="mono truncate text-2xs text-ink-3">{currentPath || '加载中…'}</div>
          </div>
          <Button
            variant="ghost"
            size="icon-sm"
            onClick={() => onOpenChange(false)}
            aria-label="关闭"
          >
            <X />
          </Button>
        </div>

        <div className="flex items-center gap-2 border-b border-hairline px-4 py-2">
          <Button
            variant="outline"
            size="sm"
            disabled={!query.data?.parent}
            onClick={() => setPath(query.data?.parent ?? '')}
          >
            <ChevronLeft />
            上一级
          </Button>
          <span className="text-2xs text-ink-3">
            点击文件夹进入，
            {isDirectoryMode ? '确认当前目录' : mode === 'files' ? '可多选文件' : '选择一个文件'}
          </span>
        </div>

        <div className="min-h-0 flex-1 overflow-auto p-2">
          {query.isPending && (
            <div className="p-6 text-center text-sm text-ink-3">正在读取目录…</div>
          )}
          {query.isError && (
            <div className="p-6 text-center text-sm text-danger">
              {query.error instanceof Error ? query.error.message : '目录读取失败'}
            </div>
          )}
          {!query.isPending && !query.isError && entries.length === 0 && (
            <div className="p-6 text-center text-sm text-ink-3">当前目录没有可选内容</div>
          )}
          {entries.map((entry) => (
            <button
              key={`${entry.isDir ? 'd' : 'f'}:${entry.path}`}
              type="button"
              onClick={() => enter(entry)}
              className={cn(
                'flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm hover:bg-canvas',
                selected.includes(entry.path) && 'bg-brand-soft text-brand',
              )}
            >
              {entry.isDir ? (
                <Folder className="size-4 shrink-0 text-brand" />
              ) : (
                <FileText className="size-4 shrink-0 text-ink-3" />
              )}
              <span className="min-w-0 flex-1 truncate">{entry.name}</span>
              {!entry.isDir && entry.size !== undefined && (
                <span className="text-2xs text-ink-3">{fmtBytes(entry.size)}</span>
              )}
            </button>
          ))}
        </div>

        <div className="flex items-center justify-between gap-3 border-t border-hairline px-4 py-3">
          <span className="truncate text-2xs text-ink-3">
            {mode === 'directory'
              ? currentPath
              : selected.length > 0
                ? `已选 ${selected.length} 个文件`
                : '尚未选择文件'}
          </span>
          <div className="flex gap-2">
            <Button variant="outline" onClick={() => onOpenChange(false)}>
              取消
            </Button>
            <Button
              onClick={confirm}
              disabled={mode === 'directory' ? !currentPath : selected.length === 0}
            >
              确认选择
            </Button>
          </div>
        </div>
      </div>
    </div>
  )
}
