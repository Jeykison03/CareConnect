import { useMutation } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { Button, Checkbox, formValues, FormError, Input } from '@/components/ui'
import { api } from '@/lib/api'
import { isoToday } from '@/lib/format'
import { AuthHead } from './AuthLayout'
import { PasswordInput, passwordOk } from './fields'

export function Consents() {
  return (
    <fieldset className="space-y-4 rounded-xl bg-mist p-4">
      <legend className="sr-only">Consent</legend>
      <Checkbox name="accept_data_processing" required label="I agree that my care team may use the information I enter.">Needed to use CareConnect.</Checkbox>
      <Checkbox name="accept_ai_analysis" label="I agree to AI-written summaries of my check-ins.">Optional. Your name is not shared, and you can change this later.</Checkbox>
    </fieldset>
  )
}
export const consentValues = (form: HTMLFormElement) => {
  const data = new FormData(form)
  return { accept_data_processing: data.has('accept_data_processing'), accept_ai_analysis: data.has('accept_ai_analysis') }
}

export function Register() {
  const [password, setPassword] = useState('')
  const navigate = useNavigate()
  const register = useMutation({
    mutationFn: (body: Record<string, unknown>) => api.post('/auth/register', body),
    onSuccess: (_, body) => navigate('/verify-email', { state: { email: body.email } }),
  })
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const { full_name, email, date_of_birth } = formValues(event.currentTarget)
    register.mutate({ full_name, email, date_of_birth, password, ...consentValues(event.currentTarget) })
  }
  return (
    <>
      <AuthHead title="Create your account">For patients. Doctors and nurses receive an invitation from their hospital.</AuthHead>
      <form onSubmit={submit} className="space-y-5">
        <FormError error={register.error} />
        <Input name="full_name" label="Full name" required minLength={2} maxLength={120} autoComplete="name" />
        <Input name="email" label="Email address" type="email" required autoComplete="email" hint="We will send a six-digit code to confirm it." />
        <Input name="date_of_birth" label="Date of birth" type="date" required min="1900-01-01" max={isoToday()} autoComplete="bday" />
        <PasswordInput value={password} onChange={setPassword} isNew />
        <Consents />
        <Button type="submit" busy={register.isPending} disabled={!passwordOk(password)} className="w-full">Create account</Button>
      </form>
      <p className="mt-6 text-[15px] text-muted">Already have an account? <Link to="/login" className="font-semibold text-teal-dark underline-offset-4 hover:underline">Sign in</Link></p>
    </>
  )
}
