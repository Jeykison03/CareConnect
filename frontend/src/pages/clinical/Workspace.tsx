import { useQuery } from '@tanstack/react-query'
import { Activity, CalendarDays, CheckCircle2, ChevronRight, ClipboardList, HeartPulse, MessageSquare, TriangleAlert, UserPlus, UsersRound } from 'lucide-react'
import { motion } from 'motion/react'
import { useCallback, useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { CountBars, Sparkline } from '@/components/charts'
import { AlertStatusBadge, Badge, Button, Card, ConditionBadge, cx, Empty, FormError, formValues, Input, Load, Modal, PageHead, Pager, SearchBox, Segments, Select, SeverityBadge, Skeleton, Stat, useSave } from '@/components/ui'
import { api, get } from '@/lib/api'
import { useUser } from '@/lib/auth'
import { age, ago, dateTime, isoToday, shortDate, words } from '@/lib/format'
import type { Alert, Appointment, CheckIn, Paged, PatientRow, Staff, Task } from '@/lib/types'

interface Dashboard {
  counts: Record<'patients' | 'monitoring' | 'needs_review' | 'urgent' | 'escalated' | 'check_ins_today' | 'pending_tasks' | 'unread_messages', number>
  review_queue: PatientRow[]; alerts: Alert[]; recent_check_ins: CheckIn[]; activity: { date: string; count: number }[]
  appointments?: Appointment[]; tasks?: Task[]
  messages?: { id: string; patient_id: string; patient_name: string; concern: string; category: string; urgent: boolean; created_at: string; unread: boolean }[]
}
const All = ({ to }: { to: string }) => <Link to={to} className="text-sm font-semibold text-teal-dark hover:underline">See all</Link>

export function PatientTable({ rows }: { rows: PatientRow[] }) {
  const navigate = useNavigate()
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[720px] text-left text-[15px]">
        <thead><tr className="border-b border-line text-[13px] text-muted">{['Patient', 'Status', 'Monitoring', 'Pain, last 10', 'Last check-in', ''].map((h) => <th key={h} className="px-5 py-2.5 font-semibold">{h || <span className="sr-only">Open</span>}</th>)}</tr></thead>
        <tbody>{rows.map((p, i) => (
          <motion.tr key={p.id} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: Math.min(i * 0.025, 0.3) }} onClick={() => navigate(`/patients/${p.id}`)}
            className={cx('group cursor-pointer border-b border-line/70 last:border-0 hover:bg-[#f3f8f7]', p.severity === 'urgent' && 'shadow-[inset_4px_0_0_var(--color-urgent)]', p.severity === 'warning' && 'shadow-[inset_4px_0_0_#e2a63a]')}>
            <td className="px-5 py-3"><Link to={`/patients/${p.id}`} onClick={(e) => e.stopPropagation()} className="font-semibold group-hover:text-teal-dark">{p.full_name}</Link><span className="block text-sm text-muted">{age(p.date_of_birth)} years, {p.record_number}</span></td>
            <td className="px-5 py-3"><SeverityBadge severity={p.severity} /></td>
            <td className="px-5 py-3">{!p.episode ? <span className="text-muted">Not started</span> : p.episode.status === 'completed' ? 'Completed' : <><span className="tabular-nums">Day {p.episode.day} of {p.episode.total_days}</span>{p.episode.overdue_for_review ? <span className="block text-sm text-warn">Ready to close</span> : <span className="mt-1.5 block h-1.5 w-24 overflow-hidden rounded-full bg-line"><span className="block h-full rounded-full bg-teal" style={{ width: `${(p.episode.day / p.episode.total_days) * 100}%` }} /></span>}</>}</td>
            <td className="px-5 py-3"><Sparkline values={p.pain_history} label="Pain" /></td>
            <td className="px-5 py-3">{p.last_check_in_at ? ago(p.last_check_in_at) : <span className="text-muted">None yet</span>}{p.condition === 'worse' && <span className="block text-sm text-warn">Feeling worse</span>}</td>
            <td className="pr-4"><ChevronRight className="size-5 text-muted transition group-hover:translate-x-0.5" aria-hidden /></td>
          </motion.tr>))}</tbody>
      </table>
    </div>
  )
}

export function ClinicalDashboard() {
  const user = useUser(), doctor = user.role === 'doctor'
  const query = useQuery({ queryKey: ['dashboard'], refetchInterval: 30_000, queryFn: () => get<Dashboard>(`/${user.role}s/dashboard`) })
  return (
    <Load query={query} skeleton={<div className="space-y-5"><Skeleton className="h-16" /><div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} />)}</div><Skeleton className="h-96" /></div>}>{(d) => (
      <>
        <PageHead title={d.counts.needs_review ? `${d.counts.needs_review} ${d.counts.needs_review === 1 ? 'patient needs' : 'patients need'} your review` : 'Everyone is up to date'} action={<Link to="/patients" className="inline-flex min-h-11 items-center gap-2 rounded-xl bg-petrol px-5 font-semibold text-white hover:bg-petrol-soft"><UsersRound className="size-4" />My patients</Link>}>
          {new Date().toLocaleDateString('en-IE', { weekday: 'long', day: 'numeric', month: 'long' })}. {d.counts.check_ins_today} {d.counts.check_ins_today === 1 ? 'check-in' : 'check-ins'} received today.</PageHead>
        <div className="mb-5 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <Stat index={0} icon={TriangleAlert} label="Urgent alerts" value={d.counts.urgent} tone="urgent" /><Stat index={1} icon={HeartPulse} label="Escalated cases" value={d.counts.escalated} tone="warning" />
          <Stat index={2} icon={Activity} label={`Being monitored, of ${d.counts.patients} assigned`} value={d.counts.monitoring} />{doctor ? <Stat index={3} icon={MessageSquare} label="Unread messages" value={d.counts.unread_messages} /> : <Stat index={3} icon={ClipboardList} label="Open tasks" value={d.counts.pending_tasks} />}
        </div>
        <div className="grid gap-5 xl:grid-cols-3">
          <Card title="Review first" className="xl:col-span-3" flush action={<Link to="/patients?status=needs_review" className="text-sm font-semibold text-teal-dark hover:underline">See all</Link>}>{d.review_queue.length ? <PatientTable rows={d.review_queue} /> : <Empty title="No patients need review">New concerns appear here as soon as a check-in arrives.</Empty>}</Card>
          <Card title="Latest check-ins" className="xl:col-span-2" flush>{d.recent_check_ins.length ? <ul className="divide-y divide-line">{d.recent_check_ins.map((c) => <li key={c.id}><Link to={`/patients/${c.patient_id}?tab=check-ins`} className="flex flex-wrap items-center gap-x-4 gap-y-1.5 px-5 py-3 hover:bg-[#f3f8f7]"><strong className="min-w-40 flex-1">{c.patient_name}</strong><ConditionBadge condition={c.condition} /><span className="w-16 text-sm tabular-nums">{c.pain_level !== null && `Pain ${c.pain_level}`}</span><span className="w-24 text-right text-sm text-muted">{ago(c.submitted_at)}</span></Link></li>)}</ul> : <Empty title="No check-ins yet" />}</Card>
          <div className="space-y-5">
            <Card title="Check-ins, last 14 days"><CountBars name="Check-ins" data={d.activity.map((a) => ({ label: shortDate(a.date), count: a.count }))} /></Card>
            {d.appointments && <Card title="Next appointments" action={<All to="/appointments" />}>{d.appointments.length ? <ul className="space-y-3.5">{d.appointments.map((a) => <li key={a.id} className="flex gap-3"><CalendarDays className="mt-0.5 size-5 shrink-0 text-teal" aria-hidden /><span><Link to={`/patients/${a.patient.id}`} className="font-semibold hover:text-teal-dark hover:underline">{a.patient.full_name}</Link><span className="block text-sm text-muted">{dateTime(a.starts_at)}, {words(a.kind).toLowerCase()}</span></span></li>)}</ul> : <Empty icon={CalendarDays} title="Nothing planned" />}</Card>}
            {d.tasks && <Card title="My tasks" action={<All to="/tasks" />}>{d.tasks.length ? <ul className="space-y-3.5">{d.tasks.map((t) => <li key={t.id}><Link to={`/patients/${t.patient.id}?tab=alerts`} className="font-semibold hover:text-teal-dark hover:underline">{t.title}</Link><span className={cx('block text-sm', t.overdue ? 'text-urgent' : 'text-muted')}>{t.patient.full_name}, {t.overdue ? 'overdue since' : 'due'} {shortDate(t.due_on)}</span></li>)}</ul> : <Empty title="No open tasks" />}</Card>}
            {d.messages && <Card title="Recent messages" action={<All to="/messages" />}>{d.messages.length ? <ul className="space-y-3.5">{d.messages.map((m) => <li key={m.id}><Link to={`/messages?patient=${m.patient_id}`} className="font-semibold hover:text-teal-dark hover:underline">{m.patient_name}</Link> {m.urgent ? <Badge tone="urgent">Urgent</Badge> : m.unread && <Badge tone="teal">New</Badge>}<span className="block text-sm text-muted">{m.concern}</span></li>)}</ul> : <Empty icon={MessageSquare} title="No messages" />}</Card>}
          </div>
        </div>
      </>)}</Load>
  )
}

type Filter = 'all' | 'needs_review' | 'monitoring' | 'completed'
export function PatientList() {
  const user = useUser()
  const [params, setParams] = useSearchParams(), filter = (params.get('status') ?? 'all') as Filter
  const [search, setSearch] = useState(''), [page, setPage] = useState(1), [adding, setAdding] = useState(false)
  const query = useQuery({ queryKey: ['patients', filter, search, page], placeholderData: (p) => p, queryFn: () => get<Paged<PatientRow>>('/patients', { status: filter === 'all' ? undefined : filter, search: search || undefined, page }) })
  const me = useQuery({ queryKey: ['doctor-self'], enabled: user.role === 'doctor', queryFn: () => get<Paged<Staff>>('/doctors', { search: user.email }) })
  const find = useCallback((v: string) => { setSearch(v); setPage(1) }, [])
  return (
    <><PageHead title="My patients" action={me.data?.items.find((s) => s.id === user.id)?.can_register_patients && <Button onClick={() => setAdding(true)}><UserPlus className="size-4" />Register patient</Button>}>Patients assigned to you, most urgent first.</PageHead>
      <section className="card"><div className="flex flex-wrap items-center gap-3 p-4"><SearchBox label="Search name or record number" value={search} onChange={find} />
        <Segments label="Filter patients" value={filter} onChange={(v) => { setParams(v === 'all' ? {} : { status: v }); setPage(1) }} options={[['all', 'All'], ['needs_review', 'Needs review'], ['monitoring', 'Monitoring'], ['completed', 'Completed']]} /></div>
        <Load query={query}>{(data) => data.total === 0 ? <Empty icon={UsersRound} title="No patients match">{search ? 'Try another name or filter.' : 'Patients appear here when they are assigned to you.'}</Empty> : <><PatientTable rows={data.items} /><Pager data={data} onPage={setPage} /></>}</Load></section>
      {adding && <RegisterPatient onClose={() => setAdding(false)} />}</>
  )
}

/** Used by administrators (who choose a hospital and doctor) and by authorised doctors. */
export function RegisterPatient({ onClose, hospitals, doctors }: { onClose: () => void; hospitals?: { id: string; name: string }[]; doctors?: Staff[] }) {
  const [hospital, setHospital] = useState('')
  const save = useSave((body: object) => api.post('/patients', body), { done: 'Patient registered and invitation sent', onDone: onClose })
  return (
    <Modal title="Register patient" onClose={onClose} wide><form className="space-y-5" onSubmit={(e: FormEvent<HTMLFormElement>) => { e.preventDefault(); save.mutate(formValues(e.currentTarget)) }}>
      <p className="text-muted">The patient receives an email to activate the account. Use fictional details only.</p><FormError error={save.error} />
      <div className="grid gap-4 sm:grid-cols-2"><Input name="full_name" label="Full name" required minLength={2} /><Input name="email" label="Email address" type="email" required /><Input name="date_of_birth" label="Date of birth" type="date" required min="1900-01-01" max={isoToday()} />
        <Select name="sex" label="Sex" required defaultValue=""><option value="" disabled>Choose</option>{['female', 'male', 'other', 'undisclosed'].map((s) => <option key={s} value={s}>{words(s)}</option>)}</Select>
        <Input name="phone" label="Phone" type="tel" /><Input name="emergency_contact_name" label="Emergency contact" /><Input name="emergency_contact_phone" label="Emergency contact phone" type="tel" />
        {hospitals && <><Select name="hospital_id" label="Hospital" required value={hospital} onChange={(e) => setHospital(e.target.value)}><option value="" disabled>Choose</option>{hospitals.map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}</Select>
          <Select name="doctor_id" label="Assigned doctor" disabled={!hospital}><option value="">Assign later</option>{doctors?.filter((x) => x.hospital.id === hospital && x.is_active).map((x) => <option key={x.id} value={x.id}>{x.full_name}, {x.specialty}</option>)}</Select></>}</div>
      <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" busy={save.isPending}>Register and invite</Button></div></form></Modal>
  )
}

export function AlertsPage() {
  const [status, setStatus] = useState<'unresolved' | 'escalated' | 'resolved'>('unresolved'), [page, setPage] = useState(1)
  const query = useQuery({ queryKey: ['alerts', status, page], refetchInterval: 30_000, queryFn: () => get<Paged<Alert>>('/alerts', { status, page }) })
  return (
    <><PageHead title="Alerts" action={<Segments label="Show" value={status} onChange={(v) => { setStatus(v); setPage(1) }} options={[['unresolved', 'To review'], ['escalated', 'Escalated'], ['resolved', 'Resolved']]} />}>Raised by fixed monitoring rules, never by AI.</PageHead>
      <section className="card"><Load query={query}>{(data) => data.total === 0 ? <Empty icon={CheckCircle2} title={status === 'unresolved' ? 'Nothing to review' : 'No alerts here'} /> : (
        <><ul className="divide-y divide-line">{data.items.map((a) => <li key={a.id}><Link to={`/patients/${a.patient.id}?tab=alerts`} className="flex flex-wrap items-start gap-x-5 gap-y-2 px-5 py-4 hover:bg-[#f3f8f7]"><div className="w-32"><SeverityBadge severity={a.severity} /></div>
          <div className="min-w-60 flex-1"><strong>{a.patient.full_name}</strong><ul className="mt-0.5 text-[15px] text-muted">{a.findings.slice(0, 3).map((f) => <li key={f.code}>{f.text}</li>)}{a.findings.length > 3 && <li>and {a.findings.length - 3} more</li>}</ul></div><div className="flex flex-col items-end gap-1.5"><AlertStatusBadge status={a.status} /><span className="text-sm text-muted">{ago(a.created_at)}</span></div></Link></li>)}</ul><Pager data={data} onPage={setPage} /></>)}</Load></section></>
  )
}

export function TaskRows({ items, showPatient }: { items: Task[]; showPatient?: boolean }) {
  const update = useSave(({ id, status }: { id: string; status: string }) => api.patch(`/alerts/tasks/${id}`, { status }), { done: 'Task updated' })
  return (
    <ul className="divide-y divide-line">{items.map((t) => (
      <li key={t.id} className="flex flex-wrap items-center gap-3 px-5 py-3.5"><div className="min-w-52 flex-1"><strong className={cx(t.status === 'completed' && 'text-muted line-through')}>{t.title}</strong>{t.details && <p className="text-[15px]">{t.details}</p>}
        <p className={cx('text-sm', t.overdue ? 'text-urgent' : 'text-muted')}>{showPatient && <><Link to={`/patients/${t.patient.id}`} className="font-semibold text-teal-dark hover:underline">{t.patient.full_name}</Link>, </>}{t.overdue ? 'overdue since' : 'due'} {shortDate(t.due_on)}, {t.assignee.full_name}</p></div>
        <select aria-label={`Status of ${t.title}`} value={t.status} disabled={update.isPending} onChange={(e) => update.mutate({ id: t.id, status: e.target.value })} className="control w-auto min-h-10 py-1.5">{['pending', 'in_progress', 'completed', 'cancelled'].map((s) => <option key={s} value={s}>{words(s)}</option>)}</select></li>))}</ul>
  )
}
export function TasksPage() {
  const [view, setView] = useState<'open' | 'all'>('open'), [page, setPage] = useState(1)
  const query = useQuery({ queryKey: ['tasks', view, page], queryFn: () => get<Paged<Task>>('/alerts/tasks', { mine: true, open_only: view === 'open', page }) })
  return <><PageHead title="My tasks" action={<Segments label="Show" value={view} onChange={(v) => { setView(v); setPage(1) }} options={[['open', 'Open'], ['all', 'All']]} />}>Add tasks from a patient's record.</PageHead><section className="card"><Load query={query}>{(data) => data.total === 0 ? <Empty title="No tasks here" /> : <><TaskRows items={data.items} showPatient /><Pager data={data} onPage={setPage} /></>}</Load></section></>
}
