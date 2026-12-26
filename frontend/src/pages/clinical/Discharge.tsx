import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Plus, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { Button, Card, FormError, formValues, Input, Load, Notice, PageHead, Select, Textarea, useSave } from '@/components/ui'
import { api, get } from '@/lib/api'
import { isoToday, METRICS } from '@/lib/format'
import type { Hospital, Metric, Paged, PatientRecord, Rule, Staff } from '@/lib/types'
import { splitTimes, TIMES_HINT } from './Record'

export interface PlanDraft { title: string; instructions: string; goals: string[]; rules: Rule[] }
const LIMITS: [keyof Rule, string][] = [['critical_low', 'Urgent low'], ['low', 'Low'], ['high', 'High'], ['critical_high', 'Urgent high'], ['trend_change', 'Steady change']]

export function PlanEditor({ value, onChange }: { value: PlanDraft; onChange: (value: PlanDraft) => void }) {
  const setRule = (metric: Metric, change: Partial<Rule>) => onChange({ ...value, rules: value.rules.map((r) => (r.metric === metric ? { ...r, ...change } : r)) })
  return (
    <div className="space-y-4">
      <Input label="Plan title" required maxLength={160} value={value.title} onChange={(e) => onChange({ ...value, title: e.target.value })} />
      <Textarea label="Instructions for the patient" required rows={4} value={value.instructions} onChange={(e) => onChange({ ...value, instructions: e.target.value })} />
      <Textarea label="Goals" hint="One goal on each line, at most eight" value={value.goals.join('\n')} onChange={(e) => onChange({ ...value, goals: e.target.value.split('\n').slice(0, 8) })} />
      <fieldset><legend className="font-semibold">Monitoring rules</legend><p className="mb-3 text-sm text-muted">Going past Low or High asks the care team to review. Urgent limits also tell the patient how to get help. "Steady change" is the total rise or fall over three check-ins.</p>
        <div className="overflow-x-auto rounded-xl border border-line"><table className="w-full min-w-[720px] text-left text-sm"><thead className="bg-mist"><tr><th className="p-3">Measurement</th><th className="p-3">Requested daily</th>{LIMITS.map(([, l]) => <th key={l} className="p-3">{l}</th>)}<th className="p-3"><span className="sr-only">Remove</span></th></tr></thead>
          <tbody>{value.rules.map((r) => <tr key={r.metric} className="border-t border-line"><td className="p-3 font-semibold">{METRICS[r.metric].label}<span className="block font-normal text-muted">{METRICS[r.metric].unit}</span></td>
            <td className="p-3"><input type="checkbox" className="size-5 accent-teal" aria-label={`Request ${METRICS[r.metric].label} daily`} checked={r.required} onChange={(e) => setRule(r.metric, { required: e.target.checked })} /></td>
            {LIMITS.map(([key, label]) => <td key={key} className="p-1.5"><input type="number" step="any" aria-label={`${METRICS[r.metric].label}, ${label.toLowerCase()}`} value={(r[key] as number | null) ?? ''} onChange={(e) => setRule(r.metric, { [key]: e.target.value === '' ? null : Number(e.target.value) })} className="control min-h-10 w-20 px-2 py-1.5" /></td>)}
            <td className="p-1.5"><button type="button" aria-label={`Remove ${METRICS[r.metric].label}`} disabled={value.rules.length === 1} onClick={() => onChange({ ...value, rules: value.rules.filter((x) => x.metric !== r.metric) })} className="grid size-10 place-items-center rounded-lg text-muted hover:bg-urgent-soft hover:text-urgent disabled:opacity-40"><Trash2 className="size-4" /></button></td></tr>)}</tbody></table></div></fieldset>
    </div>
  )
}

interface MedDraft { key: number; name: string; dosage: string; times: string; instructions: string }
interface Admission { id: string; admitted_on: string; discharged_on: string | null; reason: string }

export function DischargePage() {
  const { id = '' } = useParams()
  const patient = useQuery({ queryKey: ['patient', id], queryFn: () => get<PatientRecord>(`/patients/${id}`) })
  const template = useQuery({ queryKey: ['rule-template'], staleTime: Infinity, queryFn: () => get<{ rules: Rule[]; notice: string }>('/care-plans/rule-template') })
  return <Load query={patient}>{(p) => <Load query={template}>{(t) => <Form patient={p} rules={t.rules} notice={t.notice} />}</Load>}</Load>
}
function Form({ patient, rules, notice }: { patient: PatientRecord; rules: Rule[]; notice: string }) {
  const navigate = useNavigate(), queries = useQueryClient(), id = patient.id
  const [plan, setPlan] = useState<PlanDraft>({ title: '', instructions: '', goals: [], rules }), [meds, setMeds] = useState<MedDraft[]>([])
  const admissions = useQuery({ queryKey: ['admissions', id], queryFn: () => get<Admission[]>('/admissions', { patient_id: id }) })
  const hospitals = useQuery({ queryKey: ['hospitals'], queryFn: () => get<Hospital[]>('/hospitals') })
  const nurses = useQuery({ queryKey: ['nurses'], queryFn: () => get<Paged<Staff>>('/nurses', { size: 100 }) })
  const open = admissions.data?.find((a) => !a.discharged_on)
  const save = useSave(async (v: Record<string, string>) => {
    // If the discharge is rejected, the admission stays open and is reused on the next try.
    const { admitted_on, reason, department_id, monitoring_days, ...rest } = v
    const latest = open ?? (await get<Admission[]>('/admissions', { patient_id: id })).find((a) => !a.discharged_on)
    const admission = latest ?? (await api.post<Admission>('/admissions', { patient_id: id, admitted_on, reason, department_id })).data
    return api.post('/discharge', { ...rest, admission_id: admission.id, monitoring_days: monitoring_days ? Number(monitoring_days) : undefined,
      care_plan: { ...plan, goals: plan.goals.map((g) => g.trim()).filter(Boolean) },
      medications: meds.map(({ name, dosage, times, instructions }) => ({ name, dosage, times: splitTimes(times), instructions: instructions || null })) })
  }, { done: 'Discharge saved and monitoring started', onDone: () => {
    queries.removeQueries({ queryKey: ['patient', id] }) // never show the record as it was before the discharge
    navigate(`/patients/${id}`)
  } })
  const med = (key: number, change: Partial<MedDraft>) => setMeds(meds.map((m) => (m.key === key ? { ...m, ...change } : m)))
  return (
    <><Link to={`/patients/${id}`} className="mb-3 inline-flex items-center gap-1.5 text-sm font-semibold text-teal-dark hover:underline"><ArrowLeft className="size-4" />{patient.full_name}</Link>
      <PageHead title="Discharge and recovery plan">Saving starts monitoring and shares the plan with the patient.</PageHead>
      <form className="space-y-5" onSubmit={(e: FormEvent<HTMLFormElement>) => { e.preventDefault(); save.mutate(formValues(e.currentTarget)) }}>
        <Card title="Hospital stay">{open ? <p>Open admission since {open.admitted_on}: {open.reason}</p> : <div className="grid gap-4 sm:grid-cols-2"><Input name="admitted_on" label="Admission date" type="date" max={isoToday()} required /><Select name="department_id" label="Department"><option value="">Not specified</option>{hospitals.data?.find((h) => h.id === patient.hospital?.id)?.departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</Select><div className="sm:col-span-2"><Textarea name="reason" label="Reason for admission" rows={2} required /></div></div>}</Card>
        <Card title="Discharge"><div className="grid gap-4 sm:grid-cols-2"><Input name="discharged_on" label="Discharge date" type="date" max={isoToday()} defaultValue={isoToday()} required /><Input name="follow_up_on" label="Follow-up date" type="date" min={isoToday()} /><Textarea name="diagnosis" label="Discharge diagnosis" required /><Textarea name="instructions" label="Discharge instructions" required /><Textarea name="medication_instructions" label="Medication instructions" /><Textarea name="recommendations" label="Recovery recommendations" /><Textarea name="monitoring_requirements" label="Monitoring requirements" /><Select name="nurse_id" label="Assigned nurse"><option value="">Assign later</option>{nurses.data?.items.filter((n) => n.is_active).map((n) => <option key={n.id} value={n.id}>{n.full_name}</option>)}</Select></div></Card>
        <Card title="Recovery plan"><div className="mb-5 space-y-4"><Notice tone="warning">{notice}</Notice><div className="max-w-72"><Input name="monitoring_days" label="Days of monitoring" type="number" min={1} max={180} hint="Leave empty for the hospital's standard period" /></div></div><PlanEditor value={plan} onChange={setPlan} /></Card>
        <Card title="Medication" action={<Button small variant="secondary" onClick={() => setMeds([...meds, { key: Date.now(), name: '', dosage: '', times: '08:00', instructions: '' }])}><Plus className="size-4" />Add medication</Button>}>{meds.length === 0 ? <p className="text-muted">None added.</p> : <ul className="space-y-5">{meds.map((m) => <li key={m.key} className="grid items-start gap-3 rounded-xl bg-mist p-4 sm:grid-cols-2 xl:grid-cols-[2fr_1fr_1.4fr_2fr_auto]"><Input label="Name" required value={m.name} onChange={(e) => med(m.key, { name: e.target.value })} /><Input label="Dosage" required value={m.dosage} onChange={(e) => med(m.key, { dosage: e.target.value })} /><Input label="Times" required value={m.times} title={TIMES_HINT} onChange={(e) => med(m.key, { times: e.target.value })} /><Input label="Instructions" value={m.instructions} onChange={(e) => med(m.key, { instructions: e.target.value })} /><Button variant="ghost" aria-label="Remove medication" className="mt-6" onClick={() => setMeds(meds.filter((x) => x.key !== m.key))}><Trash2 className="size-4" /></Button></li>)}</ul>}</Card>
        <FormError error={save.error} /><div className="flex justify-end gap-2"><Link to={`/patients/${id}`} className="inline-flex min-h-11 items-center px-5 font-semibold text-muted hover:text-ink">Cancel</Link><Button type="submit" busy={save.isPending}>Save and start monitoring</Button></div>
      </form></>
  )
}
