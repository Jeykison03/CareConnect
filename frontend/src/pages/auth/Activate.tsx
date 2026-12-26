import { useMutation, useQuery } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { Button, FormError, Input, Load } from '@/components/ui'
import { api } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { firstName } from '@/lib/format'
import type { Session, User } from '@/lib/types'
import { AuthHead } from './AuthLayout'
import { PasswordInput, passwordOk } from './fields'
import { consentValues, Consents } from './Register'

export function Activate() {
  const [token] = useState(() => new URLSearchParams(window.location.hash.slice(1)).get('token') ?? '')
  const [password, setPassword] = useState('')
  const { signIn } = useAuth()
  const invitation = useQuery({
    queryKey: ['invitation', token], retry: false, enabled: token.length >= 20,
    queryFn: () => api.post<User>('/auth/invitation', { token }).then((r) => r.data),
  })
  const activate = useMutation({
    mutationFn: (consents: object) => api.post<Session>('/auth/activate', { token, password, ...consents }).then((r) => r.data),
    onSuccess: signIn,
  })
  if (token.length < 20 || invitation.isError) {
    return (
      <>
        <AuthHead title="This link has expired">Activation links work once and for a limited time. Ask your care organisation to send a new one.</AuthHead>
        <Link to="/login" className="font-semibold text-teal-dark underline">Go to sign in</Link>
      </>
    )
  }
  return (
    <Load query={invitation}>{(person) => (
      <>
        <AuthHead title={`Welcome, ${firstName(person.full_name)}`}>Choose a password to activate your {person.role} account.</AuthHead>
        <form className="space-y-5" onSubmit={(e: FormEvent<HTMLFormElement>) => { e.preventDefault(); activate.mutate(person.role === 'patient' ? consentValues(e.currentTarget) : {}) }}>
          <FormError error={activate.error} />
          <Input label="Email address" value={person.email} readOnly autoComplete="username" />
          <PasswordInput value={password} onChange={setPassword} isNew />
          {person.role === 'patient' && <Consents />}
          <Button type="submit" busy={activate.isPending} disabled={!passwordOk(password)} className="w-full">Activate account</Button>
        </form>
      </>
    )}</Load>
  )
}
