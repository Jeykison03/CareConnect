import { fireEvent, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it } from 'vitest'
import { Fail, openApp } from './helpers'

it('sends signed-out visitors to the login page', async () => {
  openApp('/patients/some-id', null, {})
  expect(await screen.findByRole('heading', { name: 'Welcome back' })).toBeInTheDocument()
})

it('shows the server message when sign-in fails', async () => {
  openApp('/login', null, { 'POST /auth/login': new Fail(401, 'invalid_credentials', 'Email or password is incorrect.') })
  await userEvent.type(await screen.findByLabelText('Email address'), 'a@careconnect.test')
  await userEvent.type(screen.getByLabelText('Password'), 'wrong-password-1')
  await userEvent.click(screen.getByRole('button', { name: /Sign in/ }))
  expect(await screen.findByText('Email or password is incorrect.')).toBeInTheDocument()
})

async function reachVerification(extra: Record<string, unknown>) {
  const app = openApp('/login', null, { 'POST /auth/login': new Fail(403, 'email_not_verified', 'Confirm your email first.'), ...extra })
  await userEvent.type(await screen.findByLabelText('Email address'), 'new@careconnect.test')
  await userEvent.type(screen.getByLabelText('Password'), 'recovery-path-1')
  await userEvent.click(screen.getByRole('button', { name: /Sign in/ }))
  await screen.findByRole('heading', { name: 'Check your email' })
  return app
}

it('takes unverified people to the code page and submits a pasted code once', async () => {
  const app = await reachVerification({ 'POST /auth/verify-email': { access_token: 't', user: null } })
  fireEvent.paste(screen.getByLabelText('Digit 1'), { clipboardData: { getData: () => '123 456' } })
  expect(await screen.findByText('Email confirmed')).toBeInTheDocument()
  expect(app.sent('POST', '/auth/verify-email').map((c) => c.body)).toEqual([{ email: 'new@careconnect.test', code: '123456' }])
})

it('accepts typed digits, supports backspace, and clears a wrong code', async () => {
  const app = await reachVerification({ 'POST /auth/verify-email': new Fail(400, 'invalid_code', 'That code is not correct.') })
  await userEvent.click(screen.getByLabelText('Digit 1'))
  await userEvent.keyboard('12{Backspace}34567')
  expect(await screen.findByText('That code is not correct.')).toBeInTheDocument()
  expect(app.sent('POST', '/auth/verify-email')[0].body).toMatchObject({ code: '134567' })
  await waitFor(() => expect(screen.getByLabelText('Digit 1')).toHaveValue(''))
})
