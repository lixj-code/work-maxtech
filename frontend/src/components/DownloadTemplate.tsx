import { useEffect, useMemo, useState } from 'react'
import { Check, Download, LoaderCircle } from 'lucide-react'

import { previewApp } from '@/api'
import type { AppSpec, PreviewGroup } from '@/api/types'
import { SlotField } from '@/components/SlotField'
import { Button } from '@/components/ui/button'
import { stringValue, type SlotErrors, type SlotValues } from '@/lib/slots'

/** 分组定义与后端 lingxing_download/web_task.py 的 JOB_* / ASIN_SITES 逐字一致。 */
const GROUPS = [
  {
    id: '销量对比-周',
    note: '4×7 天 · 全站 · CNY',
    detail: '当前 / 环比 / 去年同期 / 去年环比，结束日 T-2',
    color: '#0071e3',
  },
  {
    id: '销量对比-月',
    note: '4 个整月 · 全站 · CNY',
    detail: '上月 / 上上月 / 去年同月 / 去年同月前一月',
    color: '#8e5bd9',
  },
  {
    id: '运营表',
    note: '每站 2 份（ASIN 30 天 + Listing）',
    detail: '每个选中站点导一份 30 天产品表现 ASIN 日数据 + 一份同站点 Listing',
    color: '#1f9d55',
    slot: 'sites',
    siteOptions: [
      ['US', '美国'],
      ['JP', '日本'],
      ['MX', '墨西哥'],
      ['AE', '阿联酋'],
      ['SA', '沙特'],
    ] as const,
  },
  {
    id: '关系表',
    note: 'Listing + 产品表现 + 销量统计',
    detail: '一次带齐三份原料：Listing 全站、产品表现 MSKU 14 天全站、销量统计 MSKU 分列 14 天全站',
    color: '#0b8fa8',
  },
  {
    id: '销量统计',
    note: '5 天 · CNY · 一站一文件',
    detail: '按销量统计站点每站一份（站点在 ERP 页面选择），MSKU 分列按天',
    color: '#c77c00',
    slot: 'sales_sites',
    siteOptions: [
      ['US', '美国'],
      ['DE', '德国'],
      ['AU', '澳洲'],
    ] as const,
  },
] as const

const HIDDEN_SLOTS = new Set(['jobs', 'sites', 'sales_sites', 'manifest'])

function splitCsv(value: unknown): string[] {
  return stringValue(value)
    .replace(/，/g, ',')
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean)
}

export interface DownloadTemplateProps {
  app: AppSpec
  inputs: SlotValues
  errors: SlotErrors
  onChange: (slotId: string, value: unknown) => void
  onError: (slotId: string, message: string | null) => void
}

export function DownloadTemplate({
  app,
  inputs,
  errors,
  onChange,
  onError,
}: DownloadTemplateProps) {
  const [previewGroups, setPreviewGroups] = useState<PreviewGroup[]>([])
  const [previewTotal, setPreviewTotal] = useState<number | undefined>(undefined)
  const [previewLoading, setPreviewLoading] = useState(false)
  const [previewError, setPreviewError] = useState('')

  const selectedJobs = useMemo(() => {
    const picked = splitCsv(inputs.jobs ?? app.slots.find((s) => s.id === 'jobs')?.default)
    return picked.length > 0 ? picked : [GROUPS[0].id]
  }, [inputs.jobs, app.slots])

  const selectedSites = (
    slotId: 'sites' | 'sales_sites',
    fallback: readonly (readonly [string, string])[],
  ): string[] => {
    const slotDefault = app.slots.find((s) => s.id === slotId)?.default
    const picked = splitCsv(inputs[slotId] ?? slotDefault).map((code) => code.toUpperCase())
    return picked.length > 0 ? picked : fallback.map(([code]) => code)
  }

  const previewKey = JSON.stringify({
    jobs: selectedJobs.join(','),
    sites: stringValue(inputs.sites),
    sales_sites: stringValue(inputs.sales_sites),
  })

  useEffect(() => {
    let cancelled = false
    const timer = setTimeout(() => {
      setPreviewLoading(true)
      setPreviewError('')
      previewApp(app.id, {
        jobs: selectedJobs.join(','),
        sites: stringValue(inputs.sites ?? app.slots.find((s) => s.id === 'sites')?.default),
        sales_sites: stringValue(
          inputs.sales_sites ?? app.slots.find((s) => s.id === 'sales_sites')?.default,
        ),
      })
        .then((result) => {
          if (cancelled) return
          setPreviewGroups(result.groups ?? [])
          setPreviewTotal(result.total)
          setPreviewError('')
        })
        .catch((cause: unknown) => {
          if (cancelled) return
          setPreviewError(cause instanceof Error ? cause.message : '预览失败，请稍后重试')
        })
        .finally(() => {
          if (!cancelled) setPreviewLoading(false)
        })
    }, 200)

    return () => {
      cancelled = true
      clearTimeout(timer)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [app.id, previewKey])

  const toggleJob = (job: string) => {
    const next = selectedJobs.includes(job)
      ? selectedJobs.filter((item) => item !== job)
      : [...selectedJobs, job]
    // 至少保留一个分组，避免后端回退默认值与界面不一致
    onChange('jobs', (next.length > 0 ? next : [job]).join(','))
  }

  const toggleSite = (slotId: string, code: string, current: string[]) => {
    const next = current.includes(code)
      ? current.filter((item) => item !== code)
      : [...current, code]
    onChange(slotId, (next.length > 0 ? next : [code]).join(','))
  }

  const groupOf = (id: string) => previewGroups.find((group) => group.id === id)

  const remainingSlots = app.slots.filter((slot) => !HIDDEN_SLOTS.has(slot.id))

  return (
    <div className="space-y-4">
      <section className="surface-card overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-hairline px-4 py-3 sm:px-5">
          <div>
            <div className="text-2xs font-semibold tracking-[0.12em] text-ink-3 uppercase">
              01 / 选源
            </div>
            <h2 className="mt-0.5 flex items-center gap-2 text-base font-semibold">
              <Download className="size-4 text-brand" />
              选择要导出的分组
            </h2>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs text-ink-3">
            <span>
              已选 <b className="text-ink">{selectedJobs.length}</b> / {GROUPS.length} 组
              {previewTotal !== undefined && (
                <>
                  {' '}
                  · 共 <b className="text-ink">{previewTotal}</b> 个文件
                </>
              )}
            </span>
            <Button
              type="button"
              size="xs"
              variant="outline"
              onClick={() => onChange('jobs', GROUPS.map((group) => group.id).join(','))}
            >
              全选
            </Button>
            <Button
              type="button"
              size="xs"
              variant="outline"
              onClick={() => onChange('jobs', GROUPS[0].id)}
            >
              重置
            </Button>
          </div>
        </div>

        <div className="space-y-3 p-4 sm:p-5">
          <p className="text-xs text-ink-3">
            可多选 · 一次浏览器会话按顺序建完，只登录一次；同一账号自动排队串行。
          </p>
          {previewError && (
            <div className="rounded-xl border border-warn/25 bg-warn-soft/50 px-3 py-2 text-xs text-warn">
              文件清单预览暂时不可用：{previewError}（不影响建任务）
            </div>
          )}

          <div className="grid items-start gap-3 sm:grid-cols-2">
            {GROUPS.map((group) => {
              const on = selectedJobs.includes(group.id)
              const previewGroup = groupOf(group.id)
              const currentSites =
                'slot' in group && group.slot && 'siteOptions' in group
                  ? selectedSites(group.slot, group.siteOptions)
                  : []

              return (
                <div
                  key={group.id}
                  style={{ borderColor: on ? `${group.color}66` : undefined }}
                  className={`rounded-xl border bg-white transition-colors ${on ? '' : 'border-hairline'}`}
                >
                  <button
                    type="button"
                    aria-pressed={on}
                    onClick={() => toggleJob(group.id)}
                    className="flex w-full items-start gap-2.5 p-3.5 text-left"
                  >
                    <span
                      className={`mt-0.5 inline-flex size-4 shrink-0 items-center justify-center rounded border ${
                        on ? 'border-transparent text-white' : 'border-line bg-white'
                      }`}
                      style={on ? { backgroundColor: group.color } : undefined}
                      aria-hidden="true"
                    >
                      {on && <Check className="size-3" />}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block text-sm font-medium text-ink">{group.id}</span>
                      <span className="mt-0.5 block text-2xs text-ink-3">{group.note}</span>
                    </span>
                    <span className="shrink-0 rounded-full bg-canvas px-2 py-0.5 text-2xs text-ink-3">
                      {previewGroup
                        ? `${previewGroup.count} 个文件`
                        : previewLoading
                          ? '计算中…'
                          : '—'}
                    </span>
                  </button>

                  {on && (
                    <div className="space-y-3 border-t border-hairline px-3.5 py-3">
                      <p className="text-xs leading-5 text-ink-3">{group.detail}</p>

                      {'slot' in group && group.slot && 'siteOptions' in group && (
                        <div
                          className="flex flex-wrap gap-1.5"
                          role="group"
                          aria-label={`${group.id}站点`}
                        >
                          {group.siteOptions.map(([code, label]) => {
                            const active = currentSites.includes(code)
                            return (
                              <button
                                key={code}
                                type="button"
                                aria-pressed={active}
                                onClick={() => toggleSite(group.slot!, code, currentSites)}
                                className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-2xs transition-colors ${
                                  active
                                    ? 'border-brand/40 bg-brand-soft text-brand'
                                    : 'border-hairline bg-canvas text-ink-3 hover:text-ink'
                                }`}
                              >
                                {label} {code}
                              </button>
                            )
                          })}
                        </div>
                      )}

                      {previewGroup && previewGroup.files.length > 0 ? (
                        <ul className="max-h-56 space-y-1 overflow-auto rounded-lg border border-hairline bg-canvas/40 p-2">
                          {previewGroup.files.map((item, index) => (
                            <li key={`${item.file}-${index}`} className="px-1.5 py-1 text-2xs">
                              <div className="flex items-center justify-between gap-2 text-ink-2">
                                <span className="font-medium">{item.label || item.kind}</span>
                                <span className="shrink-0 text-ink-3">{item.sites}</span>
                              </div>
                              <div className="mono mt-0.5 break-all text-ink-3">{item.file}</div>
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <p className="text-2xs text-ink-3">
                          {previewLoading ? '正在计算将下载的文件名…' : '暂无文件名预览'}
                        </p>
                      )}
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        </div>
      </section>

      {remainingSlots.length > 0 && (
        <section className="surface-card overflow-hidden">
          <div className="border-b border-hairline px-4 py-3">
            <div className="text-2xs font-semibold tracking-[0.12em] text-ink-3 uppercase">
              02 / 方式
            </div>
            <h2 className="mt-0.5 text-base font-semibold">运行方式与浏览器</h2>
          </div>
          <div className="divide-y divide-hairline">
            {remainingSlots.map((slot) => (
              <div key={`${app.id}:${slot.id}`} className="p-4">
                <SlotField
                  appId={app.id}
                  slot={slot}
                  value={inputs[slot.id]}
                  error={errors[slot.id]}
                  onChange={(value) => onChange(slot.id, value)}
                  onError={(message) => onError(slot.id, message)}
                />
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="surface-card flex items-start gap-3 p-4 text-xs leading-5 text-ink-3">
        {previewLoading ? <LoaderCircle className="mt-0.5 size-4 animate-spin text-brand" /> : null}
        <p>
          默认「只建任务」：建完拿到编号就结束，任务卡片会出现「下载」按钮，等报告生成后点它补下载即可。
        </p>
      </section>
    </div>
  )
}
