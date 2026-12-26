import { motion } from 'motion/react'
import type { ReactNode } from 'react'
import { Outlet, useLocation } from 'react-router'
import { RecoveryScene } from '@/components/RecoveryScene'

export function Logo({ light }: { light?: boolean }) {
  return (
    <span className={`inline-flex items-center gap-2.5 font-display text-lg font-bold ${light ? 'text-white' : 'text-ink'}`}>
      <img src="/favicon.svg" alt="" className="size-9" />CareConnect AI
    </span>
  )
}

export function AuthLayout() {
  const { pathname } = useLocation()
  return (
    <div className="grid min-h-dvh bg-white lg:grid-cols-[minmax(460px,5fr)_7fr]">
      <main className="order-2 flex flex-col px-5 py-7 sm:px-12 lg:order-1">
        <Logo />
        <div className="mx-auto flex w-full max-w-[410px] flex-1 flex-col justify-center py-8">
          <motion.div key={pathname} initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.35 }}>
            <Outlet />
          </motion.div>
        </div>
        <p className="text-[13px] leading-relaxed text-muted">University research prototype using synthetic data. It does not diagnose or prescribe. In an emergency, call your local emergency number.</p>
      </main>
      <aside className="relative order-1 h-48 overflow-hidden bg-petrol lg:overflow-visible sm:h-60 lg:order-2 lg:h-auto">
        <div className="absolute inset-0 lg:sticky lg:top-0 lg:h-dvh"><RecoveryScene />
        <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.3, duration: 0.7 }} className="relative p-6 text-white sm:p-10 lg:p-14">
          <p className="font-display max-w-44 text-2xl font-bold leading-[1.1] sm:max-w-md sm:text-4xl lg:text-[3.3rem]">Every day of the way home.</p>
          <p className="mt-4 hidden max-w-sm text-lg leading-relaxed text-white/90 lg:block">Your doctor and nurse follow your recovery after you leave hospital, one short check-in at a time.</p>
        </motion.div></div>
      </aside>
    </div>
  )
}

export function AuthHead({ title, children }: { title: string; children: ReactNode }) {
  return <header className="mb-7"><h1 className="text-[32px] font-bold leading-tight">{title}</h1><p className="mt-2 text-muted">{children}</p></header>
}
