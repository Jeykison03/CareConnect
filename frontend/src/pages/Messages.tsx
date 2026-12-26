import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, CircleAlert, MessageSquare, SendHorizontal, Sparkles } from 'lucide-react'
import { motion } from 'motion/react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router'
import { Avatar, Badge, Button, cx, Empty, FormError, Load, Modal, PageHead, useSave } from '@/components/ui'
import { api, get } from '@/lib/api'
import { useUser } from '@/lib/auth'
import { ago, dateTime, words } from '@/lib/format'
import type { Message, Paged } from '@/lib/types'
import { UrgentHelp } from './patient/CheckInPage'
import { useMe } from './patient/Records'

interface Thread { patient: { id: string; full_name: string; record_number: string }; last_message: string; at: string; urgent: boolean; unread: number }

function Conversation({ patientId }: { patientId: string }) {
  const user = useUser(), end = useRef<HTMLDivElement>(null)
  const [body, setBody] = useState(''), [urgent, setUrgent] = useState<string | null>(null)
  const query = useQuery({ queryKey: ['messages', patientId], refetchInterval: 15_000, queryFn: () => get<Paged<Message>>('/messages', { patient_id: patientId, size: 100 }) })
  const send = useSave(() => api.post<{ urgent_guidance: string | null }>('/messages', { patient_id: patientId, body }).then((r) => r.data), { onDone: (r) => { setBody(''); setUrgent(r.urgent_guidance) } })
  const count = query.data?.items.length
  useEffect(() => { end.current?.scrollIntoView?.({ block: 'nearest' }) }, [count])
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-5"><Load query={query}>{(data) => data.items.length === 0 ? <Empty icon={MessageSquare} title="No messages yet" /> : (
        <ol className="space-y-4">{data.items.map((m) => { const mine = m.sender.id === user.id; return (
          <motion.li key={m.id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className={cx('flex flex-col', mine ? 'items-end' : 'items-start')}>
            <p className="mb-1 text-[13px] text-muted">{mine ? 'You' : m.sender.full_name}, {dateTime(m.created_at)}</p>
            <p className={cx('max-w-[85%] whitespace-pre-line break-words rounded-2xl px-4 py-2.5 leading-relaxed', mine ? 'rounded-br-md bg-teal text-white' : 'rounded-bl-md bg-mist')}>{m.body}</p>
            {m.analysis && <div className={cx('mt-1.5 flex max-w-[85%] flex-wrap items-center gap-x-2.5 gap-y-1 rounded-xl border px-3 py-2 text-sm', m.analysis.urgent ? 'border-urgent/40 bg-urgent-soft' : 'border-line')}>
              {m.analysis.urgent ? <Badge tone="urgent" icon={CircleAlert}>Urgent wording found</Badge> : <Sparkles className="size-4 text-teal" aria-hidden />}
              <span><strong>{words(m.analysis.category ?? 'other')}</strong>: {m.analysis.concern}</span><span className="text-muted">{m.analysis.analyzed_by === 'demo' ? 'Sorted by local rules' : 'Sorted by AI'}</span></div>}
          </motion.li>) })}</ol>)}</Load><div ref={end} /></div>
      <form onSubmit={(e: FormEvent) => { e.preventDefault(); if (body.trim()) send.mutate(undefined) }} className="border-t border-line p-3 sm:p-4"><FormError error={send.error} />
        <div className="flex items-end gap-2"><textarea aria-label="Message" placeholder="Write a message" rows={2} maxLength={4000} value={body} onChange={(e) => setBody(e.target.value)} className="control resize-none" />
          <Button type="submit" busy={send.isPending} disabled={!body.trim()} aria-label="Send message" className="px-4">{!send.isPending && <SendHorizontal className="size-5" />}</Button></div></form>
      {urgent && <Modal title="Please read this now" onClose={() => setUrgent(null)}><UrgentHelp text={urgent} number={/\d{3}/.exec(urgent)?.[0]} /><p className="mt-4 text-muted">Your message was also sent to your care team.</p></Modal>}
    </div>
  )
}

export function PatientMessages() {
  const me = useMe()
  return (
    <><PageHead title="Messages">Your care team reads messages during working hours. In an emergency, call 112.</PageHead>
      <Load query={me}>{(p) => p.team.length === 0 ? <div className="card"><Empty icon={MessageSquare} title="No care team yet">You can send messages once your hospital has connected you.</Empty></div> : <section className="card flex h-[calc(100dvh-270px)] min-h-96 flex-col overflow-hidden"><Conversation patientId={p.id} /></section>}</Load></>
  )
}
export function StaffMessages() {
  const [params, setParams] = useSearchParams(), selected = params.get('patient')
  const query = useQuery({ queryKey: ['threads'], refetchInterval: 20_000, queryFn: () => get<Paged<Thread>>('/messages/threads', { size: 100 }) })
  const name = query.data?.items.find((t) => t.patient.id === selected)?.patient.full_name
  return (
    <><PageHead title="Messages" />
      <div className="card grid h-[calc(100dvh-190px)] min-h-120 overflow-hidden lg:grid-cols-[340px_1fr]">
        <div className={cx('min-h-0 overflow-y-auto border-r border-line', selected && 'hidden lg:block')}><Load query={query}>{(data) => data.total === 0 ? <Empty icon={MessageSquare} title="No conversations yet" /> : (
          <ul>{data.items.map((t) => <li key={t.patient.id}><button type="button" onClick={() => setParams({ patient: t.patient.id })} aria-current={t.patient.id === selected || undefined} className={cx('flex w-full gap-3 border-b border-line/70 px-4 py-3.5 text-left hover:bg-mist', t.patient.id === selected && 'bg-teal-soft/60')}>
            <Avatar name={t.patient.full_name} /><span className="min-w-0 flex-1"><span className="flex justify-between gap-2"><strong className="truncate">{t.patient.full_name}</strong><span className="shrink-0 text-[13px] text-muted">{ago(t.at)}</span></span><span className={cx('line-clamp-2 text-sm', t.unread ? 'font-semibold' : 'text-muted')}>{t.last_message}</span>
              {(t.unread > 0 || t.urgent) && <span className="mt-1.5 flex gap-1.5">{t.urgent && <Badge tone="urgent">Urgent</Badge>}{t.unread > 0 && <Badge tone="teal">{t.unread} new</Badge>}</span>}</span></button></li>)}</ul>)}</Load></div>
        {selected ? <div className="flex min-h-0 flex-col"><div className="flex items-center gap-3 border-b border-line px-4 py-3"><button type="button" onClick={() => setParams({})} aria-label="Back to conversations" className="grid size-10 place-items-center rounded-lg hover:bg-mist lg:hidden"><ArrowLeft className="size-5" /></button><strong className="mr-auto">{name ?? 'New conversation'}</strong><Link to={`/patients/${selected}`} className="text-sm font-semibold text-teal-dark hover:underline">Open record</Link></div><Conversation key={selected} patientId={selected} /></div>
          : <div className="hidden place-content-center lg:grid"><Empty icon={MessageSquare} title="Choose a conversation" /></div>}
      </div></>
  )
}
