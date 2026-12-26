import { useQuery } from '@tanstack/react-query'
import { Activity, ArrowDownRight, ArrowRight, ArrowUpRight, Check, FileText, Minus, NotebookPen, Pencil, Phone, Plus, Sparkles, UserPlus } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import { VitalsCharts } from '@/components/charts'
import { AlertStatusBadge, Avatar, Badge, Button, Card, ConditionBadge, cx, Empty, FormError, formValues, Input, Load, Modal, Notice, Pager, Segments, Select, SeverityBadge, Textarea, useSave } from '@/components/ui'
import { api, get } from '@/lib/api'
import { useUser } from '@/lib/auth'
import { age, ago, date, dateTime, isoToday, METRICS, readings, withUnit, words } from '@/lib/format'
import type { Alert, Appointment, CarePlan, CheckIn, Discharge, Medication, Note, Paged, PatientRecord, Person, Series, Staff, Summary, Task, Trend } from '@/lib/types'
import { AppointmentRow } from '../Appointments'
import { Corrections, DischargeDetails, MedicationList } from '../patient/Records'
import { PlanEditor } from './Discharge'
import { TaskRows } from './Workspace'

type Tab = 'overview' | 'check-ins' | 'alerts' | 'plan' | 'notes'
type Dialog = null | { kind: 'note' | 'task' | 'contact' | 'escalate' | 'resolve'; alert?: Alert } | { kind: 'close' | 'nurse' | 'appointment' | 'medication' | 'plan' } | { kind: 'stop'; medication: Medication }

export function PatientRecordPage() {
  const { id = '' } = useParams(), user = useUser(), doctor = user.role === 'doctor'
  const [params, setParams] = useSearchParams(), tab = (params.get('tab') ?? 'overview') as Tab
  const [dialog, setDialog] = useState<Dialog>(null), close = () => setDialog(null)
  const query = useQuery({ queryKey: ['patient', id], queryFn: () => get<PatientRecord>(`/patients/${id}`) })
  return (
    <Load query={query}>{(p) => {
      const active = p.episode?.status === 'active'
      return (
        <>
          <header className="card mb-5 p-5 sm:p-6">
            <div className="flex flex-wrap items-start gap-5"><Avatar name={p.full_name} large />
              <div className="min-w-60 flex-1"><div className="flex flex-wrap items-center gap-3"><h1 className="text-2xl font-bold sm:text-[28px]">{p.full_name}</h1>{p.open_alerts > 0 ? <Badge tone="warning">{p.open_alerts} open {p.open_alerts === 1 ? 'alert' : 'alerts'}</Badge> : <Badge tone="good" icon={Check}>No open alerts</Badge>}</div>
                <p className="mt-1 text-muted">{age(p.date_of_birth)} years, {p.sex}, {p.record_number}{p.is_synthetic && ', synthetic record'}</p>
                <p className="mt-2 text-[15px]">{!p.episode ? 'Monitoring has not started.' : active ? <>Day <strong>{p.episode.day}</strong> of {p.episode.total_days}, until {date(p.episode.ends_on)}{p.episode.overdue_for_review && <strong className="text-warn">. The period has ended: review and close.</strong>}</> : <>Monitoring completed. {p.episode.outcome}</>}</p></div>
              <dl className="grid gap-x-8 gap-y-2 text-[15px] sm:grid-cols-2">{p.phone && <div><dt className="text-sm text-muted">Phone</dt><dd><a href={`tel:${p.phone}`} className="font-semibold hover:underline">{p.phone}</a></dd></div>}{p.emergency_contact_name && <div><dt className="text-sm text-muted">Emergency contact</dt><dd className="font-semibold">{p.emergency_contact_name}<span className="block font-normal">{p.emergency_contact_phone}</span></dd></div>}</dl></div>
            <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-line pt-4">
              <span className="mr-auto flex flex-wrap items-center gap-x-4 gap-y-1 text-[15px]">{p.team.map((m) => <span key={m.id}>{m.full_name} <span className="text-muted">{m.role}</span></span>)}</span>
              <Link to={`/messages?patient=${p.id}`} className="inline-flex min-h-9 items-center rounded-xl px-3 text-sm font-semibold text-teal-dark hover:bg-teal-soft">Message</Link>
              {doctor && <><Button small variant="ghost" onClick={() => setDialog({ kind: 'nurse' })}><UserPlus className="size-4" />Add nurse</Button><Button small variant="secondary" onClick={() => setDialog({ kind: 'appointment' })}>Schedule visit</Button>
                {active ? <Button small variant="dark" onClick={() => setDialog({ kind: 'close' })}>Close monitoring</Button> : <Link to={`/patients/${p.id}/discharge`} className="inline-flex min-h-9 items-center gap-2 rounded-xl bg-teal px-3 text-sm font-semibold text-white hover:bg-teal-dark"><FileText className="size-4" />New discharge</Link>}</>}
            </div>
          </header>
          <div className="mb-5"><Segments<Tab> label="Record section" value={tab} onChange={(t) => setParams(t === 'overview' ? {} : { tab: t })} options={[['overview', 'Overview'], ['check-ins', 'Check-ins'], ['alerts', p.open_alerts ? `Alerts (${p.open_alerts})` : 'Alerts'], ['plan', 'Plan and medication'], ['notes', 'Notes']]} /></div>
          {tab === 'overview' && <Overview id={id} />}{tab === 'check-ins' && <CheckIns id={id} />}{tab === 'alerts' && <Alerts id={id} open={setDialog} />}{tab === 'plan' && <Plan id={id} doctor={doctor} active={active} open={setDialog} />}{tab === 'notes' && <Notes id={id} open={setDialog} />}
          {dialog && <Dialogs dialog={dialog} patient={p} onClose={close} />}
        </>)
    }}</Load>
  )
}

function Overview({ id }: { id: string }) {
  const summaries = useQuery({ queryKey: ['summaries', id], queryFn: () => get<Paged<Summary>>('/ai/summaries', { patient_id: id, size: 1 }) })
  const trends = useQuery({ queryKey: ['trends', id], queryFn: () => get<{ trends: Trend[]; notice: string }>('/ai/trends', { patient_id: id }) })
  const series = useQuery({ queryKey: ['series', id], queryFn: () => get<Series[]>('/vitals/series', { patient_id: id }) })
  const latest = useQuery({ queryKey: ['check-ins', id, 1], queryFn: () => get<Paged<CheckIn>>('/check-ins', { patient_id: id }) })
  const create = useSave(() => api.post('/ai/summaries', null, { params: { patient_id: id } }), { done: 'New summary written' })
  const review = useSave((sid: string) => api.post(`/ai/summaries/${sid}/review`), { done: 'Marked as reviewed' })
  const arrows = { rising: ArrowUpRight, falling: ArrowDownRight, steady: ArrowRight, varying: Activity, not_enough_data: Minus }
  return (
    <div className="grid gap-5 xl:grid-cols-3">
      <Card className="xl:col-span-2" title={<span className="flex items-center gap-2"><Sparkles className="size-5 text-teal" aria-hidden />Recovery summary</span>} action={<Button small variant="ghost" busy={create.isPending} onClick={() => create.mutate(undefined)}>Write new summary</Button>}>
        <FormError error={create.error} /><Load query={summaries}>{(d) => { const s = d.items[0]; return !s ? <Empty icon={Sparkles} title="No summary yet">One is written after every check-in.</Empty> : (
          <><p className="text-lg leading-relaxed">{s.content}</p><div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-muted"><Badge>{s.is_demo ? 'Local templates, no AI model' : `AI-generated, ${s.model}`}</Badge><span>{ago(s.created_at)}</span>{s.reviewed_at ? <span className="text-good">Reviewed by {s.reviewed_by}</span> : <Button small variant="secondary" busy={review.isPending} onClick={() => review.mutate(s.id)}>Mark as reviewed</Button>}</div>{s.note && <p className="mt-3 text-sm text-warn">{s.note}</p>}<p className="mt-3 text-sm text-muted">Based only on what the patient reported. Check it against the record before acting on it.</p></>) }}</Load></Card>
      <Card title="Seven-day trends"><Load query={trends}>{(d) => d.trends.length === 0 ? <Empty title="No readings yet" /> : <><ul className="space-y-3">{d.trends.map((t) => { const Icon = arrows[t.direction]; return <li key={t.metric} className="flex items-center gap-3"><span className={cx('grid size-9 place-items-center rounded-lg', t.direction !== 'steady' && t.direction !== 'not_enough_data' ? 'bg-dawn-soft text-[#a4481f]' : 'bg-mist text-muted')}><Icon className="size-5" aria-hidden /></span><span className="flex-1 leading-tight">{METRICS[t.metric].label}<span className="block text-sm text-muted">{t.direction === 'not_enough_data' ? 'Too few readings' : t.direction === 'varying' ? 'Latest differs from before' : words(t.direction)}{t.slope_per_day !== null && (t.direction === 'rising' || t.direction === 'falling') && `, ${t.slope_per_day > 0 ? '+' : ''}${t.slope_per_day} a day`}</span></span><strong className="tabular-nums">{withUnit(t.metric, t.latest)}</strong></li> })}</ul><p className="mt-4 border-t border-line pt-3 text-sm text-muted">{d.notice}</p></>}</Load></Card>
      <Card title="Measurements, last 30 days" className="xl:col-span-3"><Load query={series}>{(d) => <VitalsCharts series={d} />}</Load></Card>
      {latest.data?.items[0] && <Card title="Latest check-in" className="xl:col-span-3" flush><ul><CheckInRow item={latest.data.items[0]} /></ul></Card>}
    </div>
  )
}

function CheckInRow({ item: c }: { item: CheckIn }) {
  return (
    <li className="px-5 py-4"><div className="flex flex-wrap items-center gap-2.5"><strong className="mr-auto">{dateTime(c.submitted_at)}</strong><ConditionBadge condition={c.condition} />{c.pain_level !== null && <Badge tone={c.pain_level >= 7 ? 'warning' : 'neutral'}>Pain {c.pain_level}</Badge>}{c.adherence !== 'none_prescribed' && <Badge tone={c.adherence === 'taken' ? 'neutral' : 'warning'}>Medication {c.adherence === 'partial' ? 'partly taken' : c.adherence}</Badge>}</div>
      <dl className="mt-3 flex flex-wrap gap-x-7 gap-y-2">{readings(c.vitals).map((r) => <div key={r.label}><dt className="text-[13px] text-muted">{r.label}</dt><dd className="font-semibold tabular-nums">{r.value}</dd></div>)}</dl>
      {c.symptoms.length > 0 && <p className="mt-2">Symptoms: {c.symptoms.map((s) => words(s.code).toLowerCase() + (s.note ? ` (${s.note})` : '')).join(', ')}</p>}{c.comments && <blockquote className="mt-2 border-l-3 border-dawn pl-3 italic">{c.comments}</blockquote>}
      {!!c.findings?.length && <ul className="mt-3 space-y-1 text-[15px]">{c.findings.map((f) => <li key={f.code} className={cx('flex gap-2', f.severity === 'urgent' ? 'text-urgent' : f.severity === 'warning' ? 'text-warn' : 'text-muted')}><span aria-hidden>•</span>{f.text}</li>)}</ul>}<Corrections items={c.corrections} /></li>
  )
}
function CheckIns({ id }: { id: string }) {
  const [page, setPage] = useState(1), query = useQuery({ queryKey: ['check-ins', id, page], queryFn: () => get<Paged<CheckIn>>('/check-ins', { patient_id: id, page }) })
  return <section className="card"><Load query={query}>{(d) => d.total === 0 ? <Empty title="No check-ins yet" /> : <><ul className="divide-y divide-line">{d.items.map((c) => <CheckInRow key={c.id} item={c} />)}</ul><Pager data={d} onPage={setPage} /></>}</Load></section>
}

function Alerts({ id, open }: { id: string; open: (d: Dialog) => void }) {
  const doctor = useUser().role === 'doctor'
  const alerts = useQuery({ queryKey: ['alerts', id], queryFn: () => get<Paged<Alert>>('/alerts', { patient_id: id, size: 50 }) })
  const tasks = useQuery({ queryKey: ['tasks', id], queryFn: () => get<Paged<Task>>('/alerts/tasks', { patient_id: id, size: 50 }) })
  const contacts = useQuery({ queryKey: ['contacts', id], queryFn: () => get<{ id: string; method: string; outcome: string; notes: string | null; created_at: string; staff: Person }[]>('/alerts/contacts', { patient_id: id }) })
  const take = useSave((aid: string) => api.post(`/alerts/${aid}/acknowledge`), { done: 'You are now handling this alert' })
  return (
    <div className="grid gap-5 xl:grid-cols-3"><div className="space-y-4 xl:col-span-2"><FormError error={take.error} />
      <Load query={alerts}>{(d) => d.total === 0 ? <div className="card"><Empty title="No alerts for this patient" /></div> : <>{d.items.map((a) => (
        <article key={a.id} className={cx('card p-5', a.status !== 'resolved' && a.severity === 'urgent' && 'border-urgent/50', a.status === 'resolved' && 'bg-white/60 shadow-none')}>
          <div className="flex flex-wrap items-center gap-2.5"><h2 className="mr-auto text-lg font-bold">{a.title}</h2><SeverityBadge severity={a.severity} /><AlertStatusBadge status={a.status} /></div><p className="text-sm text-muted">{dateTime(a.created_at)}</p>
          <ul className="mt-3 list-disc space-y-1 pl-5">{a.findings.map((f) => <li key={f.code}>{f.text}</li>)}</ul>
          <dl className="mt-3 space-y-1 text-[15px] text-muted">{a.acknowledged_by && <dd>Taken by {a.acknowledged_by}, {dateTime(a.acknowledged_at!)}</dd>}{a.escalated_by && <dd>Escalated by {a.escalated_by}, {dateTime(a.escalated_at!)}: {a.escalation_note}</dd>}{a.resolved_by && <dd>Resolved by {a.resolved_by}, {dateTime(a.resolved_at!)}: {a.resolution_note}</dd>}</dl>
          {a.status !== 'resolved' && <div className="mt-4 flex flex-wrap gap-2 border-t border-line pt-4">{a.status === 'open' && <Button small busy={take.isPending} onClick={() => take.mutate(a.id)}>Take this alert</Button>}<Button small variant="secondary" onClick={() => open({ kind: 'contact', alert: a })}><Phone className="size-4" />Record contact</Button><Button small variant="secondary" onClick={() => open({ kind: 'task', alert: a })}>Add task</Button>{!doctor && a.status !== 'escalated' && <Button small variant="secondary" onClick={() => open({ kind: 'escalate', alert: a })}>Escalate to doctor</Button>}{(doctor || a.status !== 'escalated') && <Button small variant="dark" onClick={() => open({ kind: 'resolve', alert: a })}>Resolve</Button>}</div>}
        </article>))}</>}</Load></div>
      <div className="space-y-5"><Card title="Tasks" flush action={<Button small variant="ghost" onClick={() => open({ kind: 'task' })}><Plus className="size-4" />Add</Button>}><Load query={tasks}>{(d) => d.total === 0 ? <Empty title="No tasks" /> : <TaskRows items={d.items} />}</Load></Card>
        <Card title="Contact history" action={<Button small variant="ghost" onClick={() => open({ kind: 'contact' })}><Plus className="size-4" />Add</Button>}><Load query={contacts}>{(d) => d.length === 0 ? <Empty icon={Phone} title="No contact recorded" /> : <ul className="space-y-4">{d.map((c) => <li key={c.id}><strong>{words(c.method)}: {words(c.outcome).toLowerCase()}</strong>{c.notes && <p>{c.notes}</p>}<p className="text-sm text-muted">{c.staff.full_name}, {dateTime(c.created_at)}</p></li>)}</ul>}</Load></Card></div></div>
  )
}

function Plan({ id, doctor, active, open }: { id: string; doctor: boolean; active: boolean; open: (d: Dialog) => void }) {
  const plans = useQuery({ queryKey: ['plans', id], queryFn: () => get<CarePlan[]>('/care-plans', { patient_id: id }) })
  const medications = useQuery({ queryKey: ['medications', id], queryFn: () => get<Medication[]>('/medications', { patient_id: id }) })
  const discharges = useQuery({ queryKey: ['discharge', id], queryFn: () => get<Discharge[]>('/discharge', { patient_id: id }) })
  const visits = useQuery({ queryKey: ['appointments', id], queryFn: () => get<Paged<Appointment>>('/appointments', { patient_id: id }) })
  const edit = doctor && active, cell = (v: number | null) => v ?? '–'
  return (
    <div className="space-y-5">
      <Load query={plans}>{(all) => all.length === 0 ? <div className="card"><Empty icon={FileText} title="No care plan yet">{doctor ? 'Record a discharge to create one.' : 'The doctor has not created one.'}</Empty></div> : (
        <Card title={all[0].title} action={edit && <Button small variant="secondary" onClick={() => open({ kind: 'plan' })}><Pencil className="size-4" />Update plan</Button>}>
          <p className="whitespace-pre-line leading-relaxed">{all[0].instructions}</p>{all[0].goals.length > 0 && <ul className="mt-3 list-disc pl-5">{all[0].goals.map((g) => <li key={g}>{g}</li>)}</ul>}
          <h3 className="mb-2 mt-6 font-bold">Monitoring rules</h3><div className="overflow-x-auto"><table className="w-full min-w-[640px] text-left text-[15px]"><thead className="border-b border-line text-[13px] text-muted"><tr>{['Measurement', 'Requested', 'Urgent low', 'Low', 'High', 'Urgent high', 'Steady change'].map((h) => <th key={h} className="py-2 pr-4 font-semibold">{h}</th>)}</tr></thead>
            <tbody>{all[0].rules.map((r) => <tr key={r.metric} className="border-b border-line/60 tabular-nums last:border-0"><td className="py-2 pr-4 font-semibold">{METRICS[r.metric].label} <span className="font-normal text-muted">{METRICS[r.metric].unit}</span></td><td>{r.required ? 'Every day' : 'If possible'}</td><td>{cell(r.critical_low)}</td><td>{cell(r.low)}</td><td>{cell(r.high)}</td><td>{cell(r.critical_high)}</td><td>{cell(r.trend_change)}</td></tr>)}</tbody></table></div>
          <p className="mt-4 text-sm text-muted">Version {all[0].version}, {date(all[0].created_at)}, {all[0].author.full_name}{all[0].change_reason && `. ${all[0].change_reason}`}</p>
          {all.length > 1 && <details className="mt-3"><summary className="font-semibold text-teal-dark">Earlier versions ({all.length - 1})</summary><ul className="mt-3 space-y-3">{all.slice(1).map((p) => <li key={p.id} className="rounded-xl bg-mist p-4"><strong>Version {p.version}: {p.title}</strong><p className="text-sm text-muted">{date(p.created_at)}, {p.author.full_name}</p><p className="mt-1 whitespace-pre-line">{p.instructions}</p></li>)}</ul></details>}</Card>)}</Load>
      <Card title="Medication" action={edit && <Button small variant="secondary" onClick={() => open({ kind: 'medication' })}><Plus className="size-4" />Add medication</Button>}><Load query={medications}>{(d) => d.length ? <MedicationList items={d} action={(m) => edit && m.active && <Button small variant="ghost" onClick={() => open({ kind: 'stop', medication: m })}>Stop</Button>} /> : <Empty title="No medication recorded" />}</Load></Card>
      <Load query={discharges}>{(d) => <>{d.map((r) => <Card key={r.id} title={`Discharge, ${date(r.admission.discharged_on ?? r.created_at)}`}><DischargeDetails record={r} /></Card>)}</>}</Load>
      <Card title="Appointments" flush><Load query={visits}>{(d) => d.total ? <ul className="divide-y divide-line">{d.items.map((a) => <AppointmentRow key={a.id} item={a} patientView />)}</ul> : <Empty title="No appointments" />}</Load></Card>
    </div>
  )
}
function Notes({ id, open }: { id: string; open: (d: Dialog) => void }) {
  const [page, setPage] = useState(1), query = useQuery({ queryKey: ['notes', id, page], queryFn: () => get<Paged<Note>>(`/patients/${id}/notes`, { page }) })
  return <Card title="Notes" flush action={<Button small onClick={() => open({ kind: 'note' })}><NotebookPen className="size-4" />Add note</Button>}><Load query={query}>{(d) => d.total === 0 ? <Empty icon={NotebookPen} title="No notes yet" /> : <><ul className="divide-y divide-line">{d.items.map((n) => <li key={n.id} className="px-5 py-4"><div className="flex flex-wrap items-center gap-2.5"><strong>{n.author.full_name}</strong><Badge tone={n.kind === 'clinical_assessment' ? 'teal' : 'neutral'}>{words(n.kind)}</Badge><span className="ml-auto text-sm text-muted">{dateTime(n.created_at)}</span></div><p className="mt-1.5 whitespace-pre-line leading-relaxed">{n.content}</p></li>)}</ul><Pager data={d} onPage={setPage} /></>}</Load></Card>
}

export const TIMES_HINT = 'Separate several times with commas, for example 08:00, 20:00'
export const splitTimes = (text = '') => text.split(',').map((t) => t.trim()).filter(Boolean)

function Dialogs({ dialog, patient, onClose }: { dialog: NonNullable<Dialog>; patient: PatientRecord; onClose: () => void }) {
  const id = patient.id, doctor = useUser().role === 'doctor', alert = 'alert' in dialog ? dialog.alert : undefined
  const nurses = useQuery({ queryKey: ['nurses'], enabled: dialog.kind === 'nurse', queryFn: () => get<Paged<Staff>>('/nurses', { size: 100 }) })
  if (dialog.kind === 'close') return <FormDialog title="Close monitoring" submit="Close monitoring" done="Monitoring closed" onClose={onClose} send={(v) => api.post(`/care-plans/episodes/${patient.episode!.id}/close`, v)}><Notice>The patient can no longer send check-ins for this period. All records stay available.</Notice><Textarea name="outcome" label="Outcome of the follow-up" required /></FormDialog>
  if (dialog.kind === 'note') return <FormDialog title="Add note" submit="Save note" done="Note saved" onClose={onClose} send={(v) => api.post(`/patients/${id}/notes`, v)}>{doctor ? <Select name="kind" label="Type" required><option value="clinical_assessment">Clinical assessment</option><option value="clinical_note">Clinical note</option></Select> : <p className="text-muted">Saved as a nursing observation.</p>}<Textarea name="content" label="Note" rows={5} required /></FormDialog>
  if (dialog.kind === 'contact') return <FormDialog title="Record contact" submit="Save" done="Contact recorded" onClose={onClose} send={(v) => api.post('/alerts/contacts', { ...v, patient_id: id, alert_id: alert?.id })}><Select name="method" label="How" required>{['phone', 'video', 'message', 'in_person'].map((m) => <option key={m} value={m}>{words(m)}</option>)}</Select><Select name="outcome" label="Result" required>{['reached', 'no_answer', 'left_message'].map((m) => <option key={m} value={m}>{words(m)}</option>)}</Select><Textarea name="notes" label="Notes" /></FormDialog>
  if (dialog.kind === 'task') return <FormDialog title="Add follow-up task" submit="Add task" done="Task added" onClose={onClose} send={(v) => api.post('/alerts/tasks', { ...v, patient_id: id, alert_id: alert?.id })}><Input name="title" label="What needs to happen" required maxLength={160} /><Input name="due_on" label="Due date" type="date" min={isoToday()} defaultValue={isoToday()} required /><Select name="assignee_id" label="Who">{<option value="">Me</option>}{patient.team.map((m) => <option key={m.id} value={m.id}>{m.full_name}</option>)}</Select><Textarea name="details" label="Details" /></FormDialog>
  if (dialog.kind === 'escalate') return <FormDialog title="Escalate to doctor" submit="Escalate" done="Escalated to the doctor" onClose={onClose} send={(v) => api.post(`/alerts/${alert!.id}/escalate`, v)}><Textarea name="note" label="What should the doctor know?" rows={4} required /></FormDialog>
  if (dialog.kind === 'resolve') return <FormDialog title="Resolve alert" submit="Resolve alert" done="Alert resolved" onClose={onClose} send={(v) => api.post(`/alerts/${alert!.id}/resolve`, v)}><Textarea name="note" label="What was done?" rows={4} required /></FormDialog>
  if (dialog.kind === 'stop') return <FormDialog title={`Stop ${dialog.medication.name}`} submit="Stop medication" done="Medication stopped" danger onClose={onClose} send={(v) => api.post(`/medications/${dialog.medication.id}/stop`, v)}><p className="text-muted">The patient will be notified.</p><Textarea name="reason" label="Reason" required /></FormDialog>
  if (dialog.kind === 'medication') return <FormDialog title="Add medication" submit="Add medication" done="Medication added" onClose={onClose} send={(v) => api.post('/medications', { ...v, times: splitTimes(v.times), patient_id: id })}><Input name="name" label="Name" required maxLength={160} /><Input name="dosage" label="Dosage" required placeholder="1 tablet" maxLength={160} /><Input name="times" label="Times" required defaultValue="08:00" hint={TIMES_HINT} /><Input name="ends_on" label="Last day" type="date" min={isoToday()} /><Textarea name="instructions" label="Instructions" /></FormDialog>
  if (dialog.kind === 'appointment') return <FormDialog title="Schedule visit" submit="Schedule" done="Appointment scheduled" onClose={onClose} send={(v) => api.post('/appointments', { ...v, minutes: Number(v.minutes), starts_at: new Date(v.starts_at).toISOString(), patient_id: id })}><Input name="starts_at" label="Date and time" type="datetime-local" required /><div className="grid grid-cols-2 gap-4"><Input name="minutes" label="Minutes" type="number" min={5} max={240} defaultValue={30} required /><Select name="kind" label="Type" required>{['in_person', 'video', 'phone'].map((k) => <option key={k} value={k}>{words(k)}</option>)}</Select></div><Input name="location" label="Location or instructions" maxLength={200} /><Input name="reason" label="Reason" required maxLength={160} /></FormDialog>
  if (dialog.kind === 'nurse') { const team = new Set(patient.team.map((m) => m.id)); return <FormDialog title="Add nurse to care team" submit="Add nurse" done="Nurse added" onClose={onClose} send={(v) => api.post(`/patients/${id}/team`, v)}><p className="text-muted">The nurse gets access to this record right away.</p><Select name="nurse_id" label="Nurse" required defaultValue=""><option value="" disabled>Choose</option>{nurses.data?.items.filter((n) => n.is_active && !team.has(n.id)).map((n) => <option key={n.id} value={n.id}>{n.full_name}</option>)}</Select></FormDialog> }
  return <PlanUpdate id={id} onClose={onClose} />
}
function FormDialog({ title, submit, done, danger, children, send, onClose }: { title: string; submit: string; done: string; danger?: boolean; children: React.ReactNode; send: (values: Record<string, string>) => Promise<unknown>; onClose: () => void }) {
  const save = useSave(send, { done, onDone: onClose })
  return <Modal title={title} onClose={onClose}><form className="space-y-4" onSubmit={(e: FormEvent<HTMLFormElement>) => { e.preventDefault(); save.mutate(formValues(e.currentTarget)) }}>{children}<FormError error={save.error} /><div className="flex justify-end gap-2 pt-1"><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" variant={danger ? 'danger' : 'primary'} busy={save.isPending}>{submit}</Button></div></form></Modal>
}
function PlanUpdate({ id, onClose }: { id: string; onClose: () => void }) {
  const plans = useQuery({ queryKey: ['plans', id], queryFn: () => get<CarePlan[]>('/care-plans', { patient_id: id }) })
  return <Modal title="Update care plan" onClose={onClose} wide><Load query={plans}>{(all) => <PlanUpdateForm plan={all[0]} onClose={onClose} />}</Load></Modal>
}
function PlanUpdateForm({ plan, onClose }: { plan: CarePlan; onClose: () => void }) {
  const [draft, setDraft] = useState({ title: plan.title, instructions: plan.instructions, goals: plan.goals, rules: plan.rules }), [reason, setReason] = useState('')
  const save = useSave(() => api.post('/care-plans', { ...draft, goals: draft.goals.map((g) => g.trim()).filter(Boolean), episode_id: plan.episode_id, change_reason: reason }), { done: 'Care plan updated', onDone: onClose })
  return <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined) }}><Notice>This saves version {plan.version + 1}. Version {plan.version} stays in the history, and the patient is notified.</Notice><PlanEditor value={draft} onChange={setDraft} /><Textarea label="Reason for the change" required value={reason} onChange={(e) => setReason(e.target.value)} /><FormError error={save.error} /><div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" busy={save.isPending}>Save new version</Button></div></form>
}
