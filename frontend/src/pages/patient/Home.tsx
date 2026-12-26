import { useQuery } from '@tanstack/react-query'
import { ArrowRight, CalendarDays, Check, HandHeart, MessageSquare, Phone, Pill, Stethoscope } from 'lucide-react'
import { motion } from 'motion/react'
import { useState } from 'react'
import { Link } from 'react-router'
import { PainArea } from '@/components/charts'
import { RecoveryPath } from '@/components/RecoveryPath'
import { Avatar, Badge, Button, Card, Confirm, Empty, Load, Skeleton, useToast } from '@/components/ui'
import { api, get } from '@/lib/api'
import { dateTime, firstName, readings, words } from '@/lib/format'
import type { Appointment, CheckIn, Episode, Medication, Person } from '@/lib/types'

interface Dashboard {
  patient: { id: string; full_name: string }; episode: Episode | null; plan: { title: string; goals: string[] } | null
  checked_in_today: boolean; days_done: number[]; latest: CheckIn | null; pain: { at: string; value: number }[]
  medications: Medication[]; appointments: Appointment[]; team: Person[]; unread_messages: number
}
const greeting = () => { const h = new Date().getHours(); return h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening' }
const actionLink = 'group inline-flex min-h-12 items-center gap-2 rounded-xl bg-dawn px-6 font-bold text-petrol transition hover:bg-[#ffc9a6] active:scale-[.98]'

/** The next dose today, or the first one tomorrow. */
function nextDose(medications: Medication[]) {
  const clock = new Date().toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })
  const doses = medications.flatMap((m) => m.times.map((time) => ({ time, medication: m }))).sort((a, b) => a.time.localeCompare(b.time))
  const later = doses.find((d) => d.time >= clock)
  const time = (later ?? doses[0])?.time
  return time ? { time, tomorrow: !later, items: doses.filter((d) => d.time === time).map((d) => d.medication) } : null
}

export function PatientHome() {
  const [asking, setAsking] = useState(false)
  const toast = useToast()
  const query = useQuery({ queryKey: ['me', 'dashboard'], queryFn: () => get<Dashboard>('/patients/me/dashboard') })
  return (
    <Load query={query} skeleton={<div className="space-y-5"><Skeleton className="h-80" /><Skeleton className="h-52" /></div>}>{(data) => {
      const { episode } = data, dose = nextDose(data.medications), active = episode?.status === 'active'
      return (
        <div className="space-y-5">
          <section className="overflow-hidden rounded-3xl bg-petrol p-6 text-white sm:p-9">
            <h1 className="text-3xl font-bold sm:text-[40px] sm:leading-tight">{greeting()}, {firstName(data.patient.full_name)}</h1>
            {!episode ? <p className="mt-3 max-w-xl text-lg text-white/85">{data.team.length ? 'Your doctor is preparing your recovery plan. It will appear here as soon as it is ready.' : 'Your account is ready. Your hospital still needs to connect you with a care team. Contact them if this takes longer than you expect.'}</p> : (
              <>
                <p className="mt-2 text-lg text-white/85">{active ? <>Day {episode.day} of {episode.total_days}. {data.checked_in_today ? 'You have checked in today. Thank you.' : 'Your check-in takes about two minutes.'}</> : 'Your monitoring is complete. Your records stay available here.'}</p>
                <div className="my-5"><RecoveryPath episode={episode} daysDone={data.days_done} /></div>
                {active && (data.checked_in_today
                  ? <p className="inline-flex min-h-12 items-center gap-2 rounded-xl bg-white/12 px-5 font-semibold"><motion.span initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ type: 'spring', bounce: 0.5, delay: 0.4 }} className="grid size-6 place-items-center rounded-full bg-dawn text-petrol"><Check className="size-4" strokeWidth={3} /></motion.span>Checked in for today</p>
                  : <Link to="/check-in" className={actionLink}>Start today's check-in <ArrowRight className="size-5 transition group-hover:translate-x-1" /></Link>)}
              </>
            )}
          </section>

          <div className="grid gap-5 lg:grid-cols-3">
            <Card title="Your pain over time" className="lg:col-span-2" action={<Link to="/progress" className="text-sm font-semibold text-teal-dark hover:underline">All measurements</Link>}>
              {data.pain.length ? <PainArea points={data.pain} /> : <Empty title="Your progress starts with the first check-in" />}
              {data.latest && (
                <dl className="mt-4 flex flex-wrap gap-2.5 border-t border-line pt-4">
                  {readings(data.latest.vitals).map(({ label, value }) => (
                    <div key={label} className="rounded-xl bg-mist px-3.5 py-2"><dt className="text-[13px] text-muted">{label}</dt><dd className="font-display font-bold">{value}</dd></div>
                  ))}
                </dl>
              )}
            </Card>
            <Card title="Next medicine" action={<Link to="/medication" className="text-sm font-semibold text-teal-dark hover:underline">Schedule</Link>}>
              {dose ? (
                <>
                  <p className="font-display text-4xl font-bold tabular-nums">{dose.time}</p><p className="text-sm text-muted">{dose.tomorrow ? 'Tomorrow' : 'Today'}</p>
                  <ul className="mt-4 space-y-3">{dose.items.map((m) => <li key={m.id} className="flex gap-3"><span className="grid size-10 shrink-0 place-items-center rounded-xl bg-dawn-soft text-[#b4532a]"><Pill className="size-5" aria-hidden /></span><span><strong className="block">{m.name}</strong><span className="text-sm text-muted">{m.dosage}{m.instructions && `. ${m.instructions}`}</span></span></li>)}</ul>
                </>
              ) : <Empty icon={Pill} title="No medicines scheduled" />}
            </Card>
            <Card title="Upcoming visits">
              {data.appointments.length ? <ul className="space-y-4">{data.appointments.map((a) => (
                <li key={a.id} className="flex gap-3"><span className="grid size-10 shrink-0 place-items-center rounded-xl bg-teal-soft text-teal-dark"><CalendarDays className="size-5" aria-hidden /></span>
                  <span><strong className="block">{dateTime(a.starts_at)}</strong><span className="text-sm text-muted">{a.clinician.full_name}, {words(a.kind).toLowerCase()}</span></span></li>))}</ul>
                : <Empty icon={CalendarDays} title="Nothing planned" />}
            </Card>
            <Card title="Your care team" className="lg:col-span-2">
              {data.team.length ? (
                <>
                  <ul className="flex flex-wrap gap-x-8 gap-y-4">{data.team.map((p) => <li key={p.id} className="flex items-center gap-3"><Avatar name={p.full_name} /><span><strong className="block">{p.full_name}</strong><span className="text-sm text-muted">{p.specialty ?? words(p.role)}</span></span></li>)}</ul>
                  <div className="mt-5 flex flex-wrap items-center gap-3 border-t border-line pt-5">
                    <Link to="/messages" className="inline-flex min-h-11 items-center gap-2 rounded-xl border border-[#9fb4b3] px-5 font-semibold hover:border-teal hover:text-teal-dark"><MessageSquare className="size-4" />Send a message{data.unread_messages > 0 && <Badge tone="teal">{data.unread_messages} new</Badge>}</Link>
                    <Button variant="ghost" onClick={() => setAsking(true)}><Phone className="size-4" />Ask for a call</Button>
                  </div>
                </>
              ) : <Empty icon={Stethoscope} title="No care team yet" />}
            </Card>
          </div>
          <p className="flex items-start gap-2.5 rounded-xl bg-dawn-soft px-4 py-3 text-[15px]"><HandHeart className="mt-0.5 size-5 shrink-0 text-[#b4532a]" aria-hidden /><span>CareConnect is not watched around the clock. If you feel seriously unwell, <strong>call 112</strong> or go to the nearest emergency department.</span></p>
          {asking && <Confirm title="Ask your care team to call?" action="Ask for a call" onClose={() => setAsking(false)} onConfirm={async () => { await api.post('/patients/me/assistance'); toast('Your care team has been asked to call you.') }}>They will see your request and contact you when they can. If this is an emergency, call 112 instead.</Confirm>}
        </div>
      )
    }}</Load>
  )
}
