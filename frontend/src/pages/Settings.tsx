import { SlidersHorizontal } from 'lucide-react'

export default function Settings() {
  return (
    <div>
      <section className="mb-5">
        <h1 className="text-[28px] leading-tight font-semibold tracking-[-0.02em] text-ink">
          设置
        </h1>
        <p className="mt-1.5 text-sm text-ink-3">管理工作目录、并发上限与上传限制等运行配置。</p>
      </section>

      <section className="surface-card flex flex-col items-center px-6 py-14 text-center">
        <span className="flex size-12 items-center justify-center rounded-2xl bg-brand-soft text-brand">
          <SlidersHorizontal size={22} aria-hidden="true" />
        </span>
        <h2 className="mt-4 text-base font-semibold">设置页尚未开放</h2>
        <p className="mt-2 max-w-md text-sm leading-6 text-ink-3">
          工作目录切换、并发上限与上传限制等配置将在后续版本接入。当前可在应用总览查看工作目录，在顶栏查看并发上限。
        </p>
      </section>
    </div>
  )
}
