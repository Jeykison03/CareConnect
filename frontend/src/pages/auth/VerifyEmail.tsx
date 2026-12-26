import { useMutation } from '@tanstack/react-query'
import { Check, MailOpen } from 'lucide-react'
import { motion } from 'motion/react'
import { useEffect, useState } from 'react'
import { Link, Navigate, useLocation } from 'react-router'
import { Button, FormError } from '@/components/ui'
import { api } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import type { Session } from '@/lib/types'
import { AuthHead } from './AuthLayout'
import { CodeInput } from './fields'

/** Resend button with a countdown, matching the server's limit. */
export function Resend({ send }: { send: () => Promise<unknown> }) {
  const [wait, setWait] = useState(45)
  const resend = useMutation({ mutationFn: send, onSuccess: () => setWait(45) })
  useEffect(() => {
    if (wait <= 0) return
    const timer = setTimeout(() => setWait(wait - 1), 1000)
    return () => clearTimeout(timer)
  }, [wait])
  return (
    <p className="text-[15px] text-muted" aria-live="off">
      {resend.isSuccess && wait > 40 && <span className="mr-1 font-semibold text-good">New code sent.</span>}
      {wait > 0 ? <>You can ask for a new code in {wait} seconds.</> : (
        <button type="button" disabled={resend.isPending} onClick={() => resend.mutate()} className="font-semibold text-teal-dark underline underline-offset-4">Send a new code</button>
      )}
    </p>
  )
}

export function VerifyEmail() {
  const email = (useLocation().state as { email?: string } | null)?.email
  const [code, setCode] = useState('')
  const { signIn } = useAuth()
  const verify = useMutation({
    mutationFn: (value: string) => api.post<Session>('/auth/verify-email', { email, code: value }).then((r) => r.data),
    onSuccess: (session) => setTimeout(() => signIn(session), 1500),
    onError: () => setCode(''),
  })
  if (!email) return <Navigate to="/login" replace />
  if (verify.isSuccess) {
    return (
      <div role="status" className="py-10 text-center">
        <motion.span initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ type: 'spring', bounce: 0.5 }} className="mx-auto grid size-24 place-items-center rounded-full bg-good text-white">
          <Check className="size-12" strokeWidth={3} aria-hidden />
        </motion.span>
        <h1 className="mt-6 text-3xl font-bold">Email confirmed</h1>
        <p className="mt-2 text-muted">Opening your care space.</p>
      </div>
    )
  }
  return (
    <>
      <motion.span initial={{ rotate: -14, scale: 0.6, opacity: 0 }} animate={{ rotate: 0, scale: 1, opacity: 1 }} transition={{ type: 'spring', bounce: 0.5 }}
        className="mb-6 grid size-16 place-items-center rounded-2xl bg-dawn-soft text-[#b4532a]"><MailOpen className="size-8" aria-hidden /></motion.span>
      <AuthHead title="Check your email">Enter the six-digit code we sent to <strong className="inline-block max-w-full wrap-anywhere text-ink">{email}</strong>.</AuthHead>
      <form onSubmit={(e) => { e.preventDefault(); verify.mutate(code) }} className="space-y-5">
        <CodeInput value={code} onChange={(v) => { if (verify.isError && v) verify.reset(); setCode(v) }} onComplete={(v) => verify.mutate(v)} invalid={verify.isError} disabled={verify.isPending} />
        <FormError error={verify.error} />
        <Button type="submit" busy={verify.isPending} disabled={code.length < 6} className="w-full">Confirm email</Button>
        <Resend send={() => api.post('/auth/resend-code', { email })} />
        <p className="text-sm text-muted">Nothing there? Check your spam folder, or <Link to="/register" className="font-semibold text-teal-dark underline">use a different address</Link>.</p>
      </form>
    </>
  )
}
