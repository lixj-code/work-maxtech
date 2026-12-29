import { Button } from '@/components/ui/button'
import { Link } from 'react-router'
import { ArrowLeft, Compass } from 'lucide-react'

export default function NotFound() {
  return (
    <div className="surface-card mx-auto max-w-xl p-8 text-center">
      <span className="mx-auto flex size-12 items-center justify-center rounded-2xl bg-brand-soft text-brand">
        <Compass size={22} aria-hidden="true" />
      </span>
      <div className="mono mt-4 text-2xs font-semibold tracking-[0.2em] text-ink-3">404</div>
      <h1 className="mt-1 text-[26px] leading-tight font-semibold tracking-[-0.02em]">
        页面不存在
      </h1>
      <p className="mt-2 text-sm leading-6 text-ink-3">
        你访问的地址没有对应的页面，可能是链接写错或该功能尚未上线。
      </p>
      <Button asChild className="mt-5">
        <Link to="/apps/relation_table">
          <ArrowLeft />
          前往关系表
        </Link>
      </Button>
    </div>
  )
}
