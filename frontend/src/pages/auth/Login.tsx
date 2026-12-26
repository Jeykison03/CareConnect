import { useMutation } from '@tanstack/react-query'
import { ArrowRight } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { Button, FormError, Input } from '@/components/ui'
import { api, errorCode } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import type { Session } from '@/lib/types'
import { AuthHead } from './AuthLayout'
import { PasswordInput } from './fields'

export function Login() {
  const [email, setEmail] = useState(''), [password, setPassword] = useState('')
  const { signIn } = useAuth()
  const navigate = useNavigate()
  const login = useMutation({
    mutationFn: () => api.post<Session>('/auth/login', { email, password }).then((r) => r.data),
    onSuccess: signIn,
    onError: (error) => { if (errorCode(error) === 'email_not_verified') navigate('/verify-email', { state: { email } }) },
  })
  const submit = (event: FormEvent) => { event.preventDefault(); login.mutate() }
  return (
    <>
      <AuthHead title="Welcome back">Sign in to continue to your care space.</AuthHead>
      <form onSubmit={submit} className="space-y-5">
        <FormError error={login.error} />
        <Input label="Email address" type="email" required autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} />
        <div>
          <PasswordInput value={password} onChange={setPassword} />
          <Link to="/forgot-password" className="mt-2 inline-block text-sm font-semibold text-teal-dark underline-offset-4 hover:underline">Forgot your password?</Link>
        </div>
        <Button type="submit" busy={login.isPending} className="group w-full">Sign in <ArrowRight className="size-4 transition group-hover:translate-x-1" /></Button>
      </form>
      <p className="mt-7 border-t border-line pt-6 text-[15px] text-muted">New patient? <Link to="/register" className="font-semibold text-teal-dark underline-offset-4 hover:underline">Create an account</Link></p>
    </>
  )
}
