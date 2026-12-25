import { Link } from 'react-router'
import { ArrowLeft, Compass } from 'lucide-react'

export default function NotFound() {
  return (
    <div className="surface-card mx-auto max-w-xl px-6 py-14 text-center">
      <span className="mx-auto flex size-12 items-center justify-center rounded-2xl bg-brand-soft text-brand">
        <Compass size={22} aria-hidden="true" />
      </span>
      <div className="mono mt-4 text-2xs font-semibold tracking-[0.2em] text-ink-3">404</div>
      <h1 className="mt-1 text-lg font-semibold">页面不存在</h1>
      <p className="mt-2 text-sm leading-6 text-ink-3">
        你访问的地址没有对应的页面，可能是链接写错或该功能尚未上线。
      </p>
      <Link
        to="/apps/relation_table"
        className="mt-5 inline-flex h-9 items-center gap-2 rounded-[10px] bg-brand px-3.5 text-sm font-medium text-white transition-colors hover:bg-[#0062c4] focus-visible:ring-2 focus-visible:ring-brand/40 focus-visible:outline-none"
      >
        <ArrowLeft size={14} aria-hidden="true" />
        前往关系表
      </Link>
    </div>
  )
}
