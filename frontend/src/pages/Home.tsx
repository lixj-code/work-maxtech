import { Activity, CircleAlert, CircleCheck, LoaderCircle, Rocket } from 'lucide-react'
import { useState } from 'react'
import { getHealth } from '@/api'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'

type HealthState =
  | { kind: 'idle' }
  | { kind: 'loading' }
  | { kind: 'ok'; status: string }
  | { kind: 'error'; message: string }

function Home() {
  const [health, setHealth] = useState<HealthState>({ kind: 'idle' })

  const handleCheckHealth = async () => {
    setHealth({ kind: 'loading' })
    try {
      const data = await getHealth()
      setHealth({ kind: 'ok', status: data.status ?? 'ok' })
    } catch (error) {
      setHealth({
        kind: 'error',
        message: error instanceof Error ? error.message : '未知错误',
      })
    }
  }

  return (
    <main className="flex min-h-svh items-center justify-center bg-muted/40 p-6">
      <Card className="w-full max-w-md">
        <CardHeader>
          <div className="mb-2 flex size-10 items-center justify-center rounded-lg bg-primary text-primary-foreground">
            <Rocket className="size-5" />
          </div>
          <CardTitle className="text-2xl">MaxTech</CardTitle>
          <CardDescription>
            Vite + React + TypeScript + Tailwind CSS + shadcn/ui 前端脚手架已就绪。
          </CardDescription>
        </CardHeader>

        <CardContent className="space-y-3">
          <p className="text-sm text-muted-foreground">
            后端默认运行在{' '}
            <code className="rounded bg-muted px-1 py-0.5">http://localhost:8000</code>
            ，开发环境下 <code className="rounded bg-muted px-1 py-0.5">/api</code> 会被代理到后端。
          </p>

          {health.kind === 'ok' && (
            <p className="flex items-center gap-2 text-sm text-emerald-600 dark:text-emerald-400">
              <CircleCheck className="size-4" />
              后端连接正常（status: {health.status}）
            </p>
          )}
          {health.kind === 'error' && (
            <p className="flex items-center gap-2 text-sm text-destructive">
              <CircleAlert className="size-4" />
              后端连接失败：{health.message}
            </p>
          )}
        </CardContent>

        <CardFooter>
          <Button onClick={handleCheckHealth} disabled={health.kind === 'loading'}>
            {health.kind === 'loading' ? (
              <LoaderCircle className="animate-spin" data-icon="inline-start" />
            ) : (
              <Activity data-icon="inline-start" />
            )}
            检查后端连接
          </Button>
        </CardFooter>
      </Card>
    </main>
  )
}

export default Home
