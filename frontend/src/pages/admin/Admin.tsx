import { useQuery } from '@tanstack/react-query'
import { Activity, Building2, CheckCircle2, Mail, Plus, ScrollText, Stethoscope, UserPlus, UsersRound, X } from 'lucide-react'
import { useCallback, useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { CountBars } from '@/components/charts'
import { Badge, Button, Card, Checkbox, Confirm, cx, Empty, FormError, formValues, Input, Load, Modal, PageHead, Pager, SearchBox, Segments, Select, Stat, useSave } from '@/components/ui'
import { api, get } from '@/lib/api'
import { useUser } from '@/lib/auth'
import { ago, dateTime, shortDate, words } from '@/lib/format'
import type { Hospital, Paged, Person, Ref, Role, Staff } from '@/lib/types'
import { RegisterPatient } from '../clinical/Workspace'

interface Stats { hospitals: number; departments: number; doctors: number; nurses: number; patients: number; active_episodes: number; completed_episodes: number; pending_activation: number; inactive_accounts: number; patients_without_team: number; episodes_by_week: { week: string; count: number }[]; by_hospital: { name: string; patients: number }[] }
interface Account { id: string; full_name: string; email: string; role: Role; is_active: boolean; activated: boolean; last_login_at: string | null }
interface PatientAccount { id: string; user_id: string; full_name: string; email: string; record_number: string; is_active: boolean; activated: boolean; hospital: Ref | null; team: Person[] }
interface Log { id: string; created_at: string; actor: string | null; actor_role: string | null; action: string; resource: string; patient_record_number: string | null; outcome: string; ip_address: string | null }

const useHospitals = () => useQuery({ queryKey: ['hospitals'], queryFn: () => get<Hospital[]>('/hospitals') })
const useStaff = (kind: 'doctors' | 'nurses') => useQuery({ queryKey: [kind, 'every'], queryFn: () => get<Paged<Staff>>(`/${kind}`, { size: 100 }) })
const Table = ({ heads, children }: { heads: string[]; children: React.ReactNode }) => <div className="overflow-x-auto"><table className="w-full min-w-[760px] text-left text-[15px]"><thead><tr className="border-b border-line text-[13px] text-muted">{heads.map((h) => <th key={h} className="px-5 py-2.5 font-semibold">{h || <span className="sr-only">Actions</span>}</th>)}</tr></thead><tbody className="[&_td]:px-5 [&_td]:py-3 [&_tr]:border-b [&_tr]:border-line/70 [&_tr:last-child]:border-0">{children}</tbody></table></div>
const State = ({ active, activated }: { active: boolean; activated: boolean }) => !active ? <Badge tone="urgent">Deactivated</Badge> : activated ? <Badge tone="good">Active</Badge> : <Badge tone="warning" icon={Mail}>Invitation sent</Badge>
const Who = ({ name, email }: { name: string; email: string }) => <td><strong className="font-semibold">{name}</strong><span className="block text-sm text-muted">{email}</span></td>

export function AdminDashboard() {
  const query = useQuery({ queryKey: ['stats'], queryFn: () => get<Stats>('/admin/stats') })
  return (
    <Load query={query}>{(s) => { const most = Math.max(1, ...s.by_hospital.map((h) => h.patients)); return (
      <><PageHead title="Platform overview">Accounts, organisation and activity. Medical records are not visible to administrators.</PageHead>
        <div className="mb-5 grid gap-4 sm:grid-cols-2 xl:grid-cols-4"><Stat index={0} icon={Building2} label={`Hospitals, ${s.departments} departments`} value={s.hospitals} /><Stat index={1} icon={Stethoscope} label="Doctors" value={s.doctors} /><Stat index={2} icon={UsersRound} label="Nurses" value={s.nurses} /><Stat index={3} icon={UserPlus} label="Registered patients" value={s.patients} /><Stat index={4} icon={Activity} label="Active monitoring episodes" value={s.active_episodes} /><Stat index={5} icon={CheckCircle2} label="Completed episodes" value={s.completed_episodes} /><Stat index={6} icon={UsersRound} label="Patients without a care team" value={s.patients_without_team} tone="warning" /><Stat index={7} icon={Mail} label="Accounts not activated" value={s.pending_activation} /></div>
        <div className="grid gap-5 lg:grid-cols-2"><Card title="New monitoring episodes by week"><CountBars name="Episodes" height={210} data={s.episodes_by_week.map((w) => ({ label: shortDate(w.week), count: w.count }))} /></Card>
          <Card title="Patients by hospital"><ul className="space-y-5">{s.by_hospital.map((h) => <li key={h.name}><div className="mb-1.5 flex justify-between gap-4"><span>{h.name}</span><strong className="tabular-nums">{h.patients}</strong></div><div className="h-2.5 rounded-r bg-mist"><div className="h-full rounded-r bg-chart-1" style={{ width: `${(h.patients / most) * 100}%` }} /></div></li>)}</ul></Card>
          <Card title="Recent activity" className="lg:col-span-2" flush action={<Link to="/audit" className="text-sm font-semibold text-teal-dark hover:underline">Open audit log</Link>}><AuditTable size={8} /></Card></div></>) }}</Load>
  )
}

function AuditTable({ size, params = {}, page = 1, onPage }: { size: number; params?: object; page?: number; onPage?: (p: number) => void }) {
  const query = useQuery({ queryKey: ['audit', size, params, page], placeholderData: (p) => p, queryFn: () => get<Paged<Log>>('/audit-logs', { size, page, ...params }) })
  return <Load query={query}>{(d) => d.total === 0 ? <Empty icon={ScrollText} title="No entries match" /> : <><Table heads={['When', 'Person', 'Action', 'Patient record', 'Result']}>{d.items.map((l) => <tr key={l.id}><td className="whitespace-nowrap tabular-nums">{dateTime(l.created_at)}</td><td>{l.actor ?? 'System'}<span className="block text-sm text-muted">{l.actor_role && words(l.actor_role)}</span></td><td>{words(l.action)}<span className="block text-sm text-muted">{words(l.resource)}</span></td><td className="tabular-nums">{l.patient_record_number ?? '–'}</td><td><Badge tone={l.outcome === 'denied' ? 'urgent' : 'neutral'}>{l.outcome === 'denied' ? 'Refused' : 'Allowed'}</Badge></td></tr>)}</Table>{onPage && <Pager data={d} onPage={onPage} />}</>}</Load>
}
export function AuditPage() {
  const [search, setSearch] = useState(''), [outcome, setOutcome] = useState<'all' | 'denied'>('all'), [page, setPage] = useState(1)
  const find = useCallback((v: string) => { setSearch(v); setPage(1) }, [])
  return <><PageHead title="Audit log">Who opened or changed what. Entries cannot be edited or deleted, and never contain medical details.</PageHead><section className="card"><div className="flex flex-wrap gap-3 p-4"><SearchBox label="Search by person" value={search} onChange={find} /><Segments label="Result" value={outcome} onChange={(v) => { setOutcome(v); setPage(1) }} options={[['all', 'Everything'], ['denied', 'Refused only']]} /></div><AuditTable size={20} page={page} onPage={setPage} params={{ search: search || undefined, outcome: outcome === 'denied' ? 'denied' : undefined }} /></section></>
}

export function StaffPage() {
  const [kind, setKind] = useState<'doctors' | 'nurses'>('doctors'), [search, setSearch] = useState(''), [page, setPage] = useState(1), [adding, setAdding] = useState(false)
  const query = useQuery({ queryKey: [kind, search, page], placeholderData: (p) => p, queryFn: () => get<Paged<Staff>>(`/${kind}`, { search: search || undefined, page }) })
  const allow = useSave(({ id, value }: { id: string; value: boolean }) => api.patch(`/doctors/${id}`, { can_register_patients: value }), { done: 'Permission updated' })
  const find = useCallback((v: string) => { setSearch(v); setPage(1) }, [])
  return (
    <><PageHead title="Doctors and nurses" action={<Button onClick={() => setAdding(true)}><Plus className="size-4" />Add {kind === 'doctors' ? 'doctor' : 'nurse'}</Button>} />
      <section className="card"><div className="flex flex-wrap gap-3 p-4"><SearchBox label="Search name or email" value={search} onChange={find} /><Segments label="Staff group" value={kind} onChange={(v) => { setKind(v); setPage(1) }} options={[['doctors', 'Doctors'], ['nurses', 'Nurses']]} /></div>
        <Load query={query}>{(d) => d.total === 0 ? <Empty title="Nobody found" /> : <><Table heads={['Name', 'Hospital', 'Patients', 'Account', ...(kind === 'doctors' ? ['Can register patients'] : [])]}>{d.items.map((s) => <tr key={s.id}><Who name={s.full_name} email={s.email} /><td>{s.hospital.name}<span className="block text-sm text-muted">{s.specialty ?? s.department}</span></td><td className="tabular-nums">{s.patients}</td><td><State active={s.is_active} activated={s.activated} /></td>{s.can_register_patients !== null && <td><input type="checkbox" className="size-5 accent-teal" aria-label={`${s.full_name} can register patients`} checked={s.can_register_patients} disabled={allow.isPending} onChange={(e) => allow.mutate({ id: s.id, value: e.target.checked })} /></td>}</tr>)}</Table><Pager data={d} onPage={setPage} /></>}</Load></section>
      {adding && <AddStaff kind={kind} onClose={() => setAdding(false)} />}</>
  )
}
function AddStaff({ kind, onClose }: { kind: 'doctors' | 'nurses'; onClose: () => void }) {
  const hospitals = useHospitals(), [hospital, setHospital] = useState('')
  const save = useSave((v: object) => api.post(`/${kind}`, v), { done: 'Account created and invitation sent', onDone: onClose })
  return <Modal title={kind === 'doctors' ? 'Add doctor' : 'Add nurse'} onClose={onClose}><form className="space-y-4" onSubmit={(e: FormEvent<HTMLFormElement>) => { e.preventDefault(); save.mutate(formValues(e.currentTarget)) }}><FormError error={save.error} /><Input name="full_name" label="Full name" required minLength={2} /><Input name="email" label="Email address" type="email" required hint="We send an activation link to this address." />
    <Select name="hospital_id" label="Hospital" required value={hospital} onChange={(e) => setHospital(e.target.value)}><option value="" disabled>Choose</option>{hospitals.data?.filter((h) => h.is_active).map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}</Select><Select name="department_id" label="Department"><option value="">Not specified</option>{hospitals.data?.find((h) => h.id === hospital)?.departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</Select>
    {kind === 'doctors' && <Input name="specialty" label="Specialty" required />}<Input name="license_number" label="Registration number" maxLength={40} /><div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" busy={save.isPending}>Create and invite</Button></div></form></Modal>
}

export function AccountsPage() {
  const [search, setSearch] = useState(''), [view, setView] = useState<'all' | 'unassigned'>('all'), [page, setPage] = useState(1), [adding, setAdding] = useState(false), [teamOf, setTeamOf] = useState<string | null>(null)
  const query = useQuery({ queryKey: ['admin-patients', search, view, page], placeholderData: (p) => p, queryFn: () => get<Paged<PatientAccount>>('/admin/patients', { search: search || undefined, unassigned: view === 'unassigned', page }) })
  const hospitals = useHospitals(), doctors = useStaff('doctors'), find = useCallback((v: string) => { setSearch(v); setPage(1) }, [])
  const selected = query.data?.items.find((p) => p.id === teamOf)
  return (
    <><PageHead title="Patients and care teams" action={<Button onClick={() => setAdding(true)}><UserPlus className="size-4" />Register patient</Button>}>Only people on a care team can open that patient's record.</PageHead>
      <section className="card"><div className="flex flex-wrap gap-3 p-4"><SearchBox label="Search name or record number" value={search} onChange={find} /><Segments label="Show" value={view} onChange={(v) => { setView(v); setPage(1) }} options={[['all', 'All patients'], ['unassigned', 'Without a team']]} /></div>
        <Load query={query}>{(d) => d.total === 0 ? <Empty title={view === 'unassigned' ? 'Every patient has a care team' : 'No patients found'} /> : <><Table heads={['Patient', 'Hospital', 'Care team', 'Account', '']}>{d.items.map((p) => <tr key={p.id}><Who name={p.full_name} email={p.record_number} /><td>{p.hospital?.name ?? <span className="text-warn">Not connected</span>}</td><td>{p.team.length ? p.team.map((m) => <span key={m.id} className="block">{m.full_name} <span className="text-sm text-muted">{m.role}</span></span>) : <span className="text-warn">Nobody assigned</span>}</td><td><State active={p.is_active} activated={p.activated} /></td><td><Button small variant="secondary" onClick={() => setTeamOf(p.id)}>Change team</Button></td></tr>)}</Table><Pager data={d} onPage={setPage} /></>}</Load></section>
      {adding && <RegisterPatient hospitals={hospitals.data?.filter((h) => h.is_active) ?? []} doctors={doctors.data?.items ?? []} onClose={() => setAdding(false)} />}{selected && <TeamDialog patient={selected} onClose={() => setTeamOf(null)} />}</>
  )
}
function TeamDialog({ patient, onClose }: { patient: PatientAccount; onClose: () => void }) {
  const doctors = useStaff('doctors'), nurses = useStaff('nurses'), team = new Set(patient.team.map((m) => m.id))
  const add = useSave((user_id: string) => api.post('/admin/assignments', { patient_id: patient.id, user_id }), { done: 'Added to the care team' })
  const remove = useSave((user_id: string) => api.delete('/admin/assignments', { params: { patient_id: patient.id, user_id } }), { done: 'Access removed' })
  const options = (all?: Paged<Staff>) => all?.items.filter((s) => s.is_active && !team.has(s.id) && (!patient.hospital || s.hospital.id === patient.hospital.id)).map((s) => <option key={s.id} value={s.id}>{s.full_name}{s.specialty && `, ${s.specialty}`}{!patient.hospital && `, ${s.hospital.name}`}</option>)
  return (
    <Modal title={`Care team of ${patient.full_name}`} onClose={onClose}><div className="space-y-5"><FormError error={add.error ?? remove.error} />
      {patient.team.length ? <ul className="divide-y divide-line rounded-xl border border-line">{patient.team.map((m) => <li key={m.id} className="flex items-center justify-between gap-3 px-4 py-2.5"><span><strong>{m.full_name}</strong> <span className="text-muted">{m.role}</span></span><Button small variant="ghost" disabled={remove.isPending} onClick={() => remove.mutate(m.id)}><X className="size-4" />Remove</Button></li>)}</ul> : <p className="text-muted">Nobody is assigned yet.{!patient.hospital && ' The first person you add also connects the patient to that hospital.'}</p>}
      <form className="flex items-end gap-2" onSubmit={(e: FormEvent<HTMLFormElement>) => { e.preventDefault(); add.mutate(formValues(e.currentTarget).user_id) }}><div className="flex-1"><Select name="user_id" label="Add someone" required defaultValue=""><option value="" disabled>Choose</option><optgroup label="Doctors">{options(doctors.data)}</optgroup><optgroup label="Nurses">{options(nurses.data)}</optgroup></Select></div><Button type="submit" busy={add.isPending}>Add</Button></form>
      <p className="text-sm text-muted">Removing someone ends their access to this record immediately.</p></div></Modal>
  )
}

export function UsersPage() {
  const me = useUser(), [search, setSearch] = useState(''), [role, setRole] = useState<'all' | Role>('all'), [page, setPage] = useState(1), [target, setTarget] = useState<Account | null>(null)
  const query = useQuery({ queryKey: ['users', search, role, page], placeholderData: (p) => p, queryFn: () => get<Paged<Account>>('/admin/users', { search: search || undefined, role: role === 'all' ? undefined : role, page }) })
  const invite = useSave((id: string) => api.post(`/admin/users/${id}/invite`), { done: 'New invitation sent' }), find = useCallback((v: string) => { setSearch(v); setPage(1) }, [])
  return (
    <><PageHead title="All accounts" /><FormError error={invite.error} /><section className="card"><div className="flex flex-wrap gap-3 p-4"><SearchBox label="Search name or email" value={search} onChange={find} /><Segments label="Role" value={role} onChange={(v) => { setRole(v); setPage(1) }} options={[['all', 'All'], ['admin', 'Administrators'], ['doctor', 'Doctors'], ['nurse', 'Nurses'], ['patient', 'Patients']]} /></div>
      <Load query={query}>{(d) => d.total === 0 ? <Empty title="No accounts found" /> : <><Table heads={['Name', 'Role', 'Account', 'Last sign-in', '']}>{d.items.map((u) => <tr key={u.id}><Who name={u.full_name} email={u.email} /><td>{words(u.role)}</td><td><State active={u.is_active} activated={u.activated} /></td><td className="text-muted">{u.last_login_at ? ago(u.last_login_at) : 'Never'}</td><td className="text-right">{!u.activated && u.is_active && <Button small variant="ghost" disabled={invite.isPending} onClick={() => invite.mutate(u.id)}>Resend invitation</Button>}{u.id !== me.id && <Button small variant="ghost" className={cx(u.is_active && 'text-urgent hover:bg-urgent-soft')} onClick={() => setTarget(u)}>{u.is_active ? 'Deactivate' : 'Reactivate'}</Button>}</td></tr>)}</Table><Pager data={d} onPage={setPage} /></>}</Load></section>
      {target && <Confirm title={`${target.is_active ? 'Deactivate' : 'Reactivate'} ${target.full_name}?`} action={target.is_active ? 'Deactivate' : 'Reactivate'} danger={target.is_active} onClose={() => setTarget(null)} onConfirm={() => api.patch(`/admin/users/${target.id}/status`, { is_active: !target.is_active })}>{target.is_active ? 'They are signed out at once and cannot sign in again. Nothing is deleted.' : 'They can sign in again with their existing password.'}</Confirm>}</>
  )
}

export function HospitalsPage() {
  const query = useHospitals(), [dialog, setDialog] = useState<{ hospital?: Hospital; department?: boolean } | null>(null)
  return <><PageHead title="Hospitals and departments" action={<Button onClick={() => setDialog({})}><Plus className="size-4" />Add hospital</Button>} />
    <Load query={query}>{(all) => all.length === 0 ? <div className="card"><Empty icon={Building2} title="Add your first hospital" /></div> : <div className="grid gap-5 lg:grid-cols-2">{all.map((h) => <Card key={h.id} title={h.name} action={h.is_active ? undefined : <Badge>Inactive</Badge>}><p className="text-muted">{h.city}{h.phone && `, ${h.phone}`}</p><ul className="mt-4 flex flex-wrap gap-2">{h.departments.map((d) => <li key={d.id}><Badge>{d.name}</Badge></li>)}</ul><div className="mt-5 flex gap-2 border-t border-line pt-4"><Button small variant="secondary" onClick={() => setDialog({ hospital: h, department: true })}>Add department</Button><Button small variant="ghost" onClick={() => setDialog({ hospital: h })}>Edit</Button></div></Card>)}</div>}</Load>
    {dialog && <HospitalDialog {...dialog} onClose={() => setDialog(null)} />}</>
}
function HospitalDialog({ hospital, department, onClose }: { hospital?: Hospital; department?: boolean; onClose: () => void }) {
  const save = useSave((form: HTMLFormElement): Promise<unknown> => { const v = formValues(form); return department ? api.post(`/hospitals/${hospital!.id}/departments`, v) : hospital ? api.patch(`/hospitals/${hospital.id}`, { ...v, is_active: new FormData(form).has('is_active') }) : api.post('/hospitals', v) }, { done: 'Saved', onDone: onClose })
  return <Modal title={department ? `Add department to ${hospital!.name}` : hospital ? 'Edit hospital' : 'Add hospital'} onClose={onClose}><form className="space-y-4" onSubmit={(e: FormEvent<HTMLFormElement>) => { e.preventDefault(); save.mutate(e.currentTarget) }}><FormError error={save.error} /><Input name="name" label="Name" required maxLength={120} defaultValue={department ? '' : hospital?.name} />{!department && <><Input name="city" label="City" required maxLength={80} defaultValue={hospital?.city} /><Input name="phone" label="Phone" type="tel" defaultValue={hospital?.phone ?? ''} />{hospital && <Checkbox name="is_active" label="Active" defaultChecked={hospital.is_active} />}</>}<div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancel</Button><Button type="submit" busy={save.isPending}>Save</Button></div></form></Modal>
}

interface AppSettings { monitoring_days_default: number; missed_check_in_days: number; symptom_severity: Record<string, string> }
export function SettingsPage() {
  const query = useQuery({ queryKey: ['settings'], queryFn: () => get<AppSettings>('/admin/settings') })
  return <><PageHead title="Settings">These apply to new check-ins. The starting values are illustrative and not clinically validated.</PageHead><Load query={query}>{(s) => <SettingsForm initial={s} />}</Load></>
}
function SettingsForm({ initial }: { initial: AppSettings }) {
  const [draft, setDraft] = useState(initial), locked = ['shortness_of_breath', 'unusual_bleeding']
  const save = useSave(async () => { for (const [key, value] of Object.entries(draft)) if (JSON.stringify(value) !== JSON.stringify(initial[key as keyof AppSettings])) await api.put(`/admin/settings/${key}`, { value }) }, { done: 'Settings saved' })
  return <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined) }}><Card title="Monitoring"><div className="grid gap-4 sm:grid-cols-2"><Input label="Standard monitoring period in days" type="number" min={1} max={180} required value={draft.monitoring_days_default} onChange={(e) => setDraft({ ...draft, monitoring_days_default: Number(e.target.value) })} /><Input label="Days without a check-in before an alert" type="number" min={1} max={14} required value={draft.missed_check_in_days} onChange={(e) => setDraft({ ...draft, missed_check_in_days: Number(e.target.value) })} /></div></Card>
    <Card title="When a patient reports a symptom"><ul className="divide-y divide-line">{Object.entries(draft.symptom_severity).map(([code, level]) => <li key={code} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0"><span className="font-semibold">{words(code)}{locked.includes(code) && <span className="block text-sm font-normal text-muted">Always urgent, for safety</span>}</span><select aria-label={`Level for ${words(code)}`} value={level} disabled={locked.includes(code)} onChange={(e) => setDraft({ ...draft, symptom_severity: { ...draft.symptom_severity, [code]: e.target.value } })} className="control w-56"><option value="info">Show in the record</option><option value="warning">Ask for a review</option><option value="urgent">Urgent</option></select></li>)}</ul></Card><FormError error={save.error} /><Button type="submit" busy={save.isPending}>Save settings</Button></form>
}
