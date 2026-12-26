import { useQuery } from '@tanstack/react-query'
import { Clock, History, Pill, Target } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { VitalsCharts } from '@/components/charts'
import { Badge, Button, Card, Checkbox, ConditionBadge, Empty, FormError, formValues, Input, Load, Modal, PageHead, Pager, Select, useSave, useToast } from '@/components/ui'
import { api, get } from '@/lib/api'
import { useAuth, useUser } from '@/lib/auth'
import { date, dateTime, METRICS, readings, words } from '@/lib/format'
import type { CarePlan, CheckIn, Discharge, Medication, Metric, Paged, Person, Series, Session } from '@/lib/types'
import { PasswordInput, passwordOk } from '../auth/fields'

interface Profile { id: string; full_name: string; record_number: string; date_of_birth: string; hospital: { name: string } | null; consents: Record<string, { granted: boolean; recorded_at: string }>; team: Person[] }
export const useMe = () => useQuery({ queryKey: ['me'], queryFn: () => get<Profile>('/patients/me') })

const Text = ({ label, children }: { label: string; children: string | null }) =>
  children ? <div><dt className="text-sm font-semibold text-muted">{label}</dt><dd className="mt-0.5 whitespace-pre-line leading-relaxed">{children}</dd></div> : null

export function DischargeDetails({ record }: { record: Discharge }) {
  return (
    <dl className="grid gap-5 sm:grid-cols-2">
      <Text label="Hospital stay">{`${date(record.admission.admitted_on)} to ${record.admission.discharged_on ? date(record.admission.discharged_on) : 'now'}${record.admission.department ? `, ${record.admission.department}` : ''}`}</Text>
      <Text label="Reason for admission">{record.admission.reason}</Text>
      <Text label="Discharge diagnosis">{record.diagnosis}</Text>
      <Text label="Follow-up date">{record.follow_up_on && date(record.follow_up_on)}</Text>
      <Text label="Instructions">{record.instructions}</Text>
      <Text label="Recommendations">{record.recommendations}</Text>
      <Text label="Medication instructions">{record.medication_instructions}</Text>
      <Text label="Monitoring">{record.monitoring_requirements}</Text>
      <Text label="Doctor">{record.doctor.full_name}</Text>
      <Text label="Nurse">{record.nurse?.full_name ?? null}</Text>
    </dl>
  )
}

export function PatientRecovery() {
  const me = useMe(), id = me.data?.id
  const plans = useQuery({ queryKey: ['plans', id], enabled: !!id, queryFn: () => get<CarePlan[]>('/care-plans', { patient_id: id }) })
  const discharges = useQuery({ queryKey: ['discharge', id], enabled: !!id, queryFn: () => get<Discharge[]>('/discharge', { patient_id: id }) })
  return (
    <>
      <PageHead title="My recovery plan">What your doctor wrote for you, and what to do at home.</PageHead>
      <div className="space-y-5">
        <Load query={plans}>{(all) => all.length === 0 ? <div className="card"><Empty title="No plan yet">Your doctor will add it after your discharge.</Empty></div> : (
          <Card title={all[0].title}>
            <p className="whitespace-pre-line text-lg leading-relaxed">{all[0].instructions}</p>
            {all[0].goals.length > 0 && <><h3 className="mb-3 mt-6 font-bold">Your goals</h3><ul className="grid gap-3 sm:grid-cols-3">{all[0].goals.map((g) => <li key={g} className="flex gap-3 rounded-xl bg-mist p-4"><Target className="mt-0.5 size-5 shrink-0 text-teal" aria-hidden />{g}</li>)}</ul></>}
            <p className="mt-5 text-sm text-muted">Version {all[0].version}, {date(all[0].created_at)}, by {all[0].author.full_name}{all[0].change_reason && `. Changed because: ${all[0].change_reason}`}</p>
          </Card>)}</Load>
        <Load query={discharges}>{(records) => <>{records.map((r) => <Card key={r.id} title="Discharge information"><DischargeDetails record={r} /></Card>)}</>}</Load>
      </div>
    </>
  )
}

export function MedicationList({ items, action }: { items: Medication[]; action?: (m: Medication) => React.ReactNode }) {
  return (
    <ul className="divide-y divide-line">
      {items.map((m) => (
        <li key={m.id} className="flex flex-wrap items-center gap-4 py-4 first:pt-0 last:pb-0">
          <span className="grid size-11 place-items-center rounded-xl bg-dawn-soft text-[#b4532a]"><Pill className="size-5" aria-hidden /></span>
          <div className="min-w-44 flex-1"><strong>{m.name}</strong> <span className="text-muted">{m.dosage}</span>{m.instructions && <p className="text-sm text-muted">{m.instructions}</p>}{m.stop_reason && <p className="text-sm text-muted">Stopped: {m.stop_reason}</p>}</div>
          {m.active ? <span className="flex flex-wrap gap-1.5">{m.times.map((t) => <Badge key={t} tone="teal" icon={Clock}>{t}</Badge>)}</span> : <Badge>Ended</Badge>}{action?.(m)}
        </li>
      ))}
    </ul>
  )
}
export function PatientMedication() {
  const id = useMe().data?.id
  const query = useQuery({ queryKey: ['medications', id], enabled: !!id, queryFn: () => get<Medication[]>('/medications', { patient_id: id }) })
  return (
    <>
      <PageHead title="Medication">Only your doctor can change this schedule. If something seems wrong, send your care team a message.</PageHead>
      <Load query={query}>{(items) => {
        const active = items.filter((m) => m.active), ended = items.filter((m) => !m.active)
        const times = [...new Set(active.flatMap((m) => m.times))].sort()
        return (
          <div className="space-y-5">
            <Card title="Every day">
              {times.length ? <ol className="relative ml-2 space-y-6 border-l-2 border-line pl-6">{times.map((t) => (
                <li key={t} className="relative"><span className="absolute -left-[31px] top-1.5 size-3 rounded-full border-2 border-white bg-teal" /><p className="font-display text-xl font-bold tabular-nums">{t}</p>
                  <ul className="mt-2 flex flex-wrap gap-2">{active.filter((m) => m.times.includes(t)).map((m) => <li key={m.id} className="rounded-xl bg-mist px-4 py-2.5"><strong>{m.name}</strong><span className="block text-sm text-muted">{m.dosage}{m.instructions && `. ${m.instructions}`}</span></li>)}</ul></li>))}</ol>
                : <Empty icon={Pill} title="No medicines scheduled" />}
            </Card>
            {ended.length > 0 && <Card title="Earlier medicines"><MedicationList items={ended} /></Card>}
          </div>)
      }}</Load>
    </>
  )
}

export function PatientProgress() {
  const id = useMe().data?.id
  const [page, setPage] = useState(1), [fixing, setFixing] = useState<CheckIn | null>(null)
  const series = useQuery({ queryKey: ['series', id], enabled: !!id, queryFn: () => get<Series[]>('/vitals/series', { patient_id: id }) })
  const history = useQuery({ queryKey: ['check-ins', id, page], enabled: !!id, queryFn: () => get<Paged<CheckIn>>('/check-ins', { patient_id: id, page, size: 10 }) })
  return (
    <>
      <PageHead title="My progress">What you have reported so far. Your care team explains what it means for you.</PageHead>
      <div className="space-y-5">
        <Card title="Measurements, last 30 days"><Load query={series}>{(data) => <VitalsCharts series={data} />}</Load></Card>
        <Card title="Your check-ins" flush>
          <Load query={history}>{(data) => data.total === 0 ? <Empty icon={History} title="No check-ins yet" /> : (
            <><ul className="divide-y divide-line">{data.items.map((c) => (
              <li key={c.id} className="px-5 py-4">
                <div className="flex flex-wrap items-center gap-2.5"><strong className="mr-auto">{dateTime(c.submitted_at)}</strong><ConditionBadge condition={c.condition} />{c.pain_level !== null && <Badge>Pain {c.pain_level}</Badge>}<Button small variant="ghost" onClick={() => setFixing(c)}>Correct a value</Button></div>
                <p className="mt-1 text-sm text-muted">{readings(c.vitals).map((r) => `${r.label} ${r.value}`).join(', ')}{c.symptoms.length > 0 && `. Symptoms: ${c.symptoms.map((s) => words(s.code).toLowerCase()).join(', ')}`}</p>
                <Corrections items={c.corrections} />
              </li>))}</ul><Pager data={data} onPage={setPage} /></>)}</Load>
        </Card>
      </div>
      {fixing && <CorrectionForm checkIn={fixing} onClose={() => setFixing(null)} />}
    </>
  )
}
export const Corrections = ({ items }: { items: CheckIn['corrections'] }) => items.length === 0 ? null : (
  <ul className="mt-2 text-sm text-warn">{items.map((c) => <li key={c.created_at}>Corrected {METRICS[c.field as Metric].label.toLowerCase()} from {c.old_value ?? 'empty'} to {c.new_value}, {dateTime(c.created_at)}: {c.reason}</li>)}</ul>)

function CorrectionForm({ checkIn, onClose }: { checkIn: CheckIn; onClose: () => void }) {
  const fields = [...(checkIn.pain_level !== null ? ['pain'] : []), ...Object.keys(checkIn.vitals)] as Metric[]
  const save = useSave((body: object) => api.post(`/check-ins/${checkIn.id}/corrections`, body), { done: 'Correction saved', onDone: onClose })
  return (
    <Modal title="Correct a value" onClose={onClose}>
      <form className="space-y-4" onSubmit={(e: FormEvent<HTMLFormElement>) => { e.preventDefault(); const v = formValues(e.currentTarget); save.mutate({ ...v, value: Number(v.value) }) }}>
        <p className="text-muted">Your care team will see both the first value and the new one.</p><FormError error={save.error} />
        <Select name="field" label="Which value?" required>{fields.map((m) => <option key={m} value={m}>{METRICS[m].label} (now {m === 'pain' ? checkIn.pain_level : checkIn.vitals[m]})</option>)}</Select>
        <Input name="value" label="Correct value" type="number" step="any" required /><Input name="reason" label="What went wrong?" required maxLength={160} placeholder="I typed the wrong number" />
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" busy={save.isPending}>Save correction</Button></div>
      </form>
    </Modal>
  )
}

export function ProfilePage() {
  const user = useUser(), { signIn } = useAuth(), toast = useToast()
  const [current, setCurrent] = useState(''), [password, setPassword] = useState('')
  const change = useSave(() => api.post<Session>('/auth/change-password', { current_password: current, new_password: password }).then((r) => r.data), {
    onDone: (session) => { signIn(session); setCurrent(''); setPassword(''); toast('Password changed. Other devices were signed out.') } })
  return (
    <>
      <PageHead title="Your profile">{user.full_name}, {user.email}</PageHead>
      <div className="grid gap-5 lg:grid-cols-2">
        {user.role === 'patient' && <PatientPrivacy />}
        <Card title="Change password"><form className="space-y-4" onSubmit={(e) => { e.preventDefault(); change.mutate(undefined) }}><FormError error={change.error} />
          <PasswordInput label="Current password" value={current} onChange={setCurrent} /><PasswordInput label="New password" value={password} onChange={setPassword} isNew />
          <Button type="submit" busy={change.isPending} disabled={!passwordOk(password) || !current}>Change password</Button></form></Card>
      </div>
    </>
  )
}
function PatientPrivacy() {
  const me = useMe()
  const save = useSave((ai_analysis: boolean) => api.put('/patients/me/consent', { ai_analysis }), { done: 'Your choice was saved' })
  return (
    <Card title="Your information"><Load query={me}>{(p) => (
      <div className="space-y-5"><dl className="grid grid-cols-2 gap-4"><Text label="Record number">{p.record_number}</Text><Text label="Date of birth">{date(p.date_of_birth)}</Text><Text label="Hospital">{p.hospital?.name ?? 'Not connected yet'}</Text></dl>
        <div className="rounded-xl bg-mist p-4"><Checkbox label="Allow AI-written summaries of my check-ins" checked={p.consents.ai_analysis?.granted ?? false} disabled={save.isPending} onChange={(e) => save.mutate(e.target.checked)}>If you switch this off, summaries are built with fixed templates and nothing is sent to an outside AI service.</Checkbox></div><FormError error={save.error} /></div>)}</Load></Card>
  )
}
