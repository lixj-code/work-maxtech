import { History } from 'lucide-react'

export default function Runs() {
  return (
    <div>
      <section className="mb-5">
        <h1 className="text-[28px] leading-tight font-semibold tracking-[-0.02em] text-ink">
          运行记录
        </h1>
        <p className="mt-1.5 text-sm text-ink-3">查看应用处理任务的状态、耗时与历史产物。</p>
      </section>

      <section className="surface-card flex flex-col items-center px-6 py-14 text-center">
        <span className="flex size-12 items-center justify-center rounded-2xl bg-brand-soft text-brand">
          <History size={22} aria-hidden="true" />
        </span>
        <h2 className="mt-4 text-base font-semibold">暂无运行记录</h2>
        <p className="mt-2 max-w-md text-sm leading-6 text-ink-3">
          完成一次应用处理后，运行历史、耗时与产物入口会汇总在这里。当前为 W1
          骨架占位，任务列表与详情将在后续版本接入。
        </p>
      </section>
    </div>
  )
}
