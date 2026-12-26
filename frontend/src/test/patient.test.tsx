import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it } from 'vitest'
import { openApp, person } from './helpers'

const form = { active: true, has_medication: true, measurements: [
  { metric: 'temperature', label: 'Temperature', unit: '°C', required: true, min: 30, max: 45 },
  { metric: 'systolic', label: 'Systolic', unit: 'mmHg', required: false, min: 50, max: 260 },
  { metric: 'diastolic', label: 'Diastolic', unit: 'mmHg', required: false, min: 30, max: 160 } ] }
const next = () => userEvent.click(screen.getByRole('button', { name: /Next/ }))

it('walks through a check-in and sends exactly what was entered', async () => {
  const app = openApp('/check-in', person('patient'), { 'GET /check-ins/form': form, 'POST /check-ins': { team_notified: true, urgent_guidance: null } })
  expect(await screen.findByRole('button', { name: /Next/ })).toBeDisabled()
  await userEvent.click(screen.getByRole('button', { name: 'Feeling worse' })); await next()
  await userEvent.click(await screen.findByRole('button', { name: /^6,/ })); await next()
  await userEvent.type(await screen.findByLabelText(/Temperature/), '37.8')
  await userEvent.type(screen.getByLabelText(/Systolic/), '130')
  expect(screen.getByText('Enter both blood pressure numbers.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: /Next/ })).toBeDisabled()
  await userEvent.type(screen.getByLabelText(/Diastolic/), '85'); await next()
  await userEvent.click(await screen.findByRole('button', { name: 'Swelling' })); await next()
  await userEvent.click(await screen.findByRole('button', { name: 'Some of it' })); await next()
  await userEvent.type(await screen.findByLabelText(/Comments/), 'Knee is stiff')
  await userEvent.click(screen.getByRole('button', { name: 'Send check-in' }))
  expect(await screen.findByText('Check-in sent')).toBeInTheDocument()
  expect(app.sent('POST', '/check-ins')[0].body).toEqual({ condition: 'worse', pain_level: 6, adherence: 'partial', comments: 'Knee is stiff', contact_requested: false,
    vitals: { temperature: 37.8, systolic: 130, diastolic: 85 }, symptoms: [{ code: 'swelling', note: null }] })
})

it('gives emergency instructions as soon as a red-flag symptom is chosen, before sending', async () => {
  const app = openApp('/check-in', person('patient'), { 'GET /check-ins/form': { ...form, measurements: [] } })
  await userEvent.click(await screen.findByRole('button', { name: 'About the same' })); await next()
  await userEvent.click(await screen.findByRole('button', { name: /^2,/ })); await next()
  await userEvent.click(await screen.findByRole('button', { name: 'Shortness of breath' }))
  expect(screen.getByRole('alert')).toHaveTextContent('call 112 now')
  expect(screen.getByRole('link', { name: 'Call 112' })).toHaveAttribute('href', 'tel:112')
  expect(app.sent('POST', '/check-ins')).toHaveLength(0)
})

it('does not offer clinical or admin pages to a patient', async () => {
  openApp('/patients', person('patient'), {})
  expect(await screen.findByText('This page does not exist')).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Audit log' })).not.toBeInTheDocument()
})

it('keeps the emergency instructions when a harmless symptom is chosen too', async () => {
  openApp('/check-in', person('patient'), { 'GET /check-ins/form': { ...form, measurements: [] } })
  await userEvent.click(await screen.findByRole('button', { name: 'About the same' })); await next()
  await userEvent.click(await screen.findByRole('button', { name: /^2,/ })); await next()
  await userEvent.click(await screen.findByRole('button', { name: 'Swelling' }))
  await userEvent.click(await screen.findByRole('button', { name: 'Shortness of breath' }))
  expect(screen.getByRole('alert')).toHaveTextContent('call 112 now')
})
