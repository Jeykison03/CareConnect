import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it } from 'vitest'
import { Fail, openApp, paged, person } from './helpers'

const patient = { id: 'p1', full_name: 'Test Person', record_number: 'CC-1', date_of_birth: '1960-05-01', sex: 'female', phone: null, emergency_contact_name: null, emergency_contact_phone: null, is_synthetic: true, hospital: null, team: [], open_alerts: 1,
  episode: { id: 'e1', status: 'active', starts_on: '2026-01-01', ends_on: '2026-01-14', day: 4, total_days: 14, outcome: null, closed_at: null, overdue_for_review: false } }
const alert = { id: 'a1', patient, source: 'check_in', severity: 'warning', status: 'acknowledged', title: 'Check-in needs review', created_at: '2026-01-04T08:00:00Z', findings: [{ code: 'pain_trend', severity: 'warning', text: 'Pain has risen by 4 over 3 check-ins.' }],
  acknowledged_by: null, acknowledged_at: null, escalated_by: null, escalated_at: null, escalation_note: null, resolved_by: null, resolved_at: null, resolution_note: null }
const record = { 'GET /patients/p1': patient, 'GET /alerts': paged([alert]), 'GET /alerts/tasks': paged([]), 'GET /alerts/contacts': [] }

it('lets a nurse escalate an alert with a note for the doctor', async () => {
  const app = openApp('/patients/p1?tab=alerts', person('nurse'), { ...record, 'POST /alerts/a1/escalate': {} })
  expect(await screen.findByText('Pain has risen by 4 over 3 check-ins.')).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Escalate to doctor' }))
  const dialog = screen.getByRole('dialog')
  await userEvent.type(within(dialog).getByLabelText(/What should the doctor know/), 'Pain is rising')
  await userEvent.click(within(dialog).getByRole('button', { name: 'Escalate' }))
  expect(await screen.findByText('Escalated to the doctor')).toBeInTheDocument()
  expect(app.sent('POST', '/alerts/a1/escalate')[0].body).toEqual({ note: 'Pain is rising' })
})

it('gives nurses no controls to change the plan or medication', async () => {
  openApp('/patients/p1?tab=plan', person('nurse'), { ...record, 'GET /care-plans': [], 'GET /medications': [], 'GET /discharge': [], 'GET /appointments': paged([]) })
  await screen.findByText('No medication recorded')
  for (const name of ['Add medication', 'Update plan', 'Close monitoring']) expect(screen.queryByRole('button', { name })).not.toBeInTheDocument()
})

it('shows only an error when the server refuses a record', async () => {
  openApp('/patients/p2', person('doctor'), { 'GET /patients/p2': new Fail(404, 'not_found', 'Patient not found.') })
  expect(await screen.findByText('Patient not found.')).toBeInTheDocument()
})

it('asks before deactivating an account', async () => {
  const user = { id: 'u9', full_name: 'Dr Someone Else', email: 's@careconnect.test', role: 'doctor', is_active: true, activated: true, last_login_at: null }
  const app = openApp('/users', person('admin'), { 'GET /admin/users': paged([user]), 'PATCH /admin/users/u9/status': {} })
  await userEvent.click(await screen.findByRole('button', { name: 'Deactivate' }))
  expect(app.sent('PATCH', '/admin/users/u9/status')).toHaveLength(0)
  await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Deactivate' }))
  await screen.findByRole('button', { name: 'Deactivate' })
  expect(app.sent('PATCH', '/admin/users/u9/status')[0].body).toEqual({ is_active: false })
})

it('shows the started monitoring, not the old record, right after a discharge', async () => {
  const before = { ...patient, episode: null }
  let discharged = false
  const rule = { metric: 'pain', required: true, low: null, high: 6, critical_low: null, critical_high: 9, trend_change: 3 }
  const app = openApp('/patients/p1/discharge', person('doctor'), {
    'GET /patients/p1': () => (discharged ? patient : before), 'GET /care-plans/rule-template': { rules: [rule], notice: 'Illustrative values.' },
    'GET /admissions': [], 'GET /hospitals': [], 'GET /nurses': paged([]), 'POST /admissions': { id: 'adm' }, 'POST /discharge': () => { discharged = true; return {} },
    'GET /ai/summaries': paged([]), 'GET /ai/trends': { trends: [], notice: '' }, 'GET /vitals/series': [], 'GET /check-ins': paged([]),
  })
  const fill = async (name: RegExp, text: string) => userEvent.type(await screen.findByLabelText(name), text)
  await fill(/^Admission date/, '2026-01-01'); await fill(/^Reason for admission/, 'Planned repair')
  await fill(/^Discharge diagnosis/, 'Repaired'); await fill(/^Discharge instructions/, 'Rest')
  await fill(/^Plan title/, 'Recovery'); await fill(/^Instructions for the patient/, 'Check in daily')
  await userEvent.click(screen.getByRole('button', { name: 'Save and start monitoring' }))
  expect(await screen.findByRole('heading', { name: 'Test Person' })).toBeInTheDocument()
  expect(screen.queryByText('Monitoring has not started.')).not.toBeInTheDocument()
  const sent = app.sent('POST', '/discharge')[0].body as Record<string, unknown>
  expect(sent).toMatchObject({ admission_id: 'adm', care_plan: { title: 'Recovery', goals: [], rules: [rule] }, medications: [] })
  expect(sent).not.toHaveProperty('monitoring_days')
})
