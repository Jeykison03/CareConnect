import { useQuery } from '@tanstack/react-query'
import { CalendarDays, MapPin, Phone, Video } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { Badge, Button, Confirm, Empty, Load, PageHead, Pager, Segments } from '@/components/ui'
import { api, get } from '@/lib/api'
import { useUser } from '@/lib/auth'
import { time, words } from '@/lib/format'
import type { Appointment, Paged } from '@/lib/types'

const ICONS = { in_person: MapPin, video: Video, phone: Phone }
export function AppointmentRow({ item, patientView, onCancel, onComplete }: { item: Appointment; patientView: boolean; onCancel?: () => void; onComplete?: () => void }) {
  const when = new Date(item.starts_at), Icon = ICONS[item.kind]
  return (
    <li className="flex flex-wrap items-center gap-4 p-4 sm:px-5">
      <div className="w-16 shrink-0 overflow-hidden rounded-xl border border-line text-center"><div className="bg-petrol py-0.5 text-[13px] font-semibold text-white">{when.toLocaleDateString('en-IE', { month: 'short' })}</div><div className="py-1 font-display text-2xl font-bold">{when.getDate()}</div></div>
      <div className="min-w-48 flex-1"><p className="font-semibold">{when.toLocaleDateString('en-IE', { weekday: 'long' })}, {time(when)} <span className="font-normal text-muted">({item.minutes} min)</span></p>
        <p>{patientView ? item.clinician.full_name : <Link to={`/patients/${item.patient.id}`} className="font-semibold text-teal-dark hover:underline">{item.patient.full_name}</Link>}: {item.reason}</p>
        <p className="flex items-center gap-1.5 text-sm text-muted"><Icon className="size-4" aria-hidden />{words(item.kind)}{item.location && `, ${item.location}`}</p></div>
      {item.status !== 'scheduled' && <Badge tone={item.status === 'completed' ? 'good' : 'neutral'}>{words(item.status)}</Badge>}
      {item.status === 'scheduled' && onCancel && <span className="flex gap-2">{when < new Date() && <Button small variant="secondary" onClick={onComplete}>Mark as completed</Button>}<Button small variant="ghost" onClick={onCancel}>Cancel</Button></span>}
    </li>
  )
}
export function Appointments() {
  const { role } = useUser()
  const [view, setView] = useState<'upcoming' | 'all'>('upcoming'), [page, setPage] = useState(1), [change, setChange] = useState<{ item: Appointment; status: string } | null>(null)
  const query = useQuery({ queryKey: ['appointments', view, page], queryFn: () => get<Paged<Appointment>>('/appointments', { upcoming: view === 'upcoming', page }) })
  return (
    <><PageHead title="Appointments" action={<Segments label="Show" value={view} onChange={(v) => { setView(v); setPage(1) }} options={[['upcoming', 'Upcoming'], ['all', 'All']]} />}>{role === 'doctor' ? 'Schedule a visit from the patient\'s record.' : undefined}</PageHead>
      <section className="card"><Load query={query}>{(data) => data.total === 0 ? <Empty icon={CalendarDays} title="No appointments to show" /> : (
        <><ul className="divide-y divide-line">{data.items.map((a) => <AppointmentRow key={a.id} item={a} patientView={role === 'patient'} onCancel={role === 'doctor' ? () => setChange({ item: a, status: 'cancelled' }) : undefined} onComplete={() => setChange({ item: a, status: 'completed' })} />)}</ul><Pager data={data} onPage={setPage} /></>)}</Load></section>
      {change && <Confirm title={change.status === 'cancelled' ? 'Cancel this appointment?' : 'Mark as completed?'} action={change.status === 'cancelled' ? 'Cancel appointment' : 'Mark as completed'} danger={change.status === 'cancelled'} onClose={() => setChange(null)} onConfirm={() => api.patch(`/appointments/${change.item.id}`, { status: change.status })}>{change.item.patient.full_name}, {time(change.item.starts_at)}. {change.status === 'cancelled' && 'The patient will be notified.'}</Confirm>}</>
  )
}
