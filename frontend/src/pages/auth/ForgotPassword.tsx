import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { Button, FormError, Input } from '@/components/ui'
import { api } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import type { Session } from '@/lib/types'
import { AuthHead } from './AuthLayout'
import { CodeInput, PasswordInput, passwordOk } from './fields'
import { Resend } from './VerifyEmail'

export function ForgotPassword() {
  const [email, setEmail] = useState(''), [code, setCode] = useState(''), [password, setPassword] = useState('')
  const { signIn } = useAuth()
  const ask = useMutation({ mutationFn: () => api.post('/auth/forgot-password', { email }) })
  const reset = useMutation({
    mutationFn: () => api.post<Session>('/auth/reset-password', { email, code, password }).then((r) => r.data),
    onSuccess: signIn,
    onError: () => setCode(''),
  })
  const back = <p className="mt-6"><Link to="/login" className="font-semibold text-teal-dark underline-offset-4 hover:underline">Back to sign in</Link></p>
  if (!ask.isSuccess) {
    return (
      <>
        <AuthHead title="Reset your password">We will send a six-digit code to your email address.</AuthHead>
        <form onSubmit={(e) => { e.preventDefault(); ask.mutate() }} className="space-y-5">
          <FormError error={ask.error} />
          <Input label="Email address" type="email" required autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} />
          <Button type="submit" busy={ask.isPending} className="w-full">Send code</Button>
        </form>
        {back}
      </>
    )
  }
  return (
    <>
      <AuthHead title="Choose a new password">If <strong className="inline-block max-w-full wrap-anywhere text-ink">{email}</strong> has an account, a code is on its way.</AuthHead>
      <form onSubmit={(e) => { e.preventDefault(); reset.mutate() }} className="space-y-5">
        <CodeInput value={code} onChange={setCode} invalid={reset.isError && !code} />
        <FormError error={reset.error} />
        <PasswordInput label="New password" value={password} onChange={setPassword} isNew />
        <Button type="submit" busy={reset.isPending} disabled={code.length < 6 || !passwordOk(password)} className="w-full">Save and sign in</Button>
        <Resend send={() => api.post('/auth/forgot-password', { email })} />
      </form>
      {back}
    </>
  )
}
