import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, ArrowRight, Check, CircleAlert, PhoneCall } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Link } from 'react-router'
import { Button, Checkbox, cx, Empty, FormError, Input, Load, Textarea } from '@/components/ui'
import { api, get } from '@/lib/api'
import { words } from '@/lib/format'
import type { Condition, Metric } from '@/lib/types'

interface FormSpec {
  active: boolean; has_medication: boolean; emergency_number?: string
  measurements: { metric: Metric; label: string; unit: string; required: boolean; min: number; max: number }[]
}
interface Result { team_notified: boolean; urgent_guidance: string | null }
const SYMPTOMS = ['swelling', 'fever', 'dizziness', 'nausea', 'shortness_of_breath', 'unusual_bleeding', 'other']
const RED_FLAGS = ['shortness_of_breath', 'unusual_bleeding']
const PAIN_WORDS = ['No pain', 'Very mild', 'Mild', 'Mild', 'Moderate', 'Moderate', 'Strong', 'Strong', 'Severe', 'Severe', 'Worst imaginable']

/** mood runs from -1 (worse) to 1 (better) and bends the mouth. */
function Face({ mood, size = 72 }: { mood: number; size?: number }) {
  const fill = mood > 0.3 ? '#bfe5d0' : mood > -0.4 ? '#ffe2b8' : '#ffc7b5'
  return (
    <svg width={size} height={size} viewBox="0 0 72 72" aria-hidden>
      <motion.circle cx="36" cy="36" r="33" initial={false} animate={{ fill }} /><circle cx="25" cy="30" r="3.6" fill="#12343b" /><circle cx="47" cy="30" r="3.6" fill="#12343b" />
      <motion.path fill="none" stroke="#12343b" strokeWidth="3.6" strokeLinecap="round" initial={false} animate={{ d: `M23 ${47 - mood * 3} Q36 ${47 + mood * 11} 49 ${47 - mood * 3}` }} />
    </svg>
  )
}

export function UrgentHelp({ text, number = '112' }: { text: string; number?: string }) {
  return (
    <div role="alert" className="rounded-2xl bg-urgent p-5 text-white">
      <p className="flex gap-3 text-lg font-semibold leading-snug"><CircleAlert className="mt-0.5 size-6 shrink-0" aria-hidden />{text}</p>
      <a href={`tel:${number}`} className="mt-4 inline-flex min-h-12 items-center gap-2 rounded-xl bg-white px-6 text-lg font-bold text-urgent"><PhoneCall className="size-5" aria-hidden />Call {number}</a>
    </div>
  )
}

export function CheckInPage() {
  const query = useQuery({ queryKey: ['check-in-form'], queryFn: () => get<FormSpec>('/check-ins/form') })
  return <div className="mx-auto max-w-2xl"><Load query={query}>{(spec) => (spec.active ? <Wizard spec={spec} /> : <div className="card"><Empty title="No active monitoring plan">Check-ins open when your doctor starts your plan.<br /><Link to="/" className="font-semibold text-teal-dark underline">Back to home</Link></Empty></div>)}</Load></div>
}

function Wizard({ spec }: { spec: FormSpec }) {
  const [step, setStep] = useState(0), [direction, setDirection] = useState(1)
  const [condition, setCondition] = useState<Condition | null>(null)
  const [pain, setPain] = useState<number | null>(null)
  const [vitals, setVitals] = useState<Partial<Record<Metric, string>>>({})
  const [symptoms, setSymptoms] = useState<string[] | null>(null)
  const [otherNote, setOtherNote] = useState('')
  const [adherence, setAdherence] = useState<string | null>(spec.has_medication ? null : 'none_prescribed')
  const [comments, setComments] = useState(''), [contact, setContact] = useState(false)
  const queries = useQueryClient(), heading = useRef<HTMLHeadingElement>(null)
  const measurements = spec.measurements.filter((m) => m.metric !== 'pain')
  const number = spec.emergency_number ?? '112'
  const redFlag = symptoms?.some((s) => RED_FLAGS.includes(s))

  const submit = useMutation({
    mutationFn: () => api.post<Result>('/check-ins', {
      condition, pain_level: pain, adherence, comments: comments.trim() || null, contact_requested: contact,
      vitals: Object.fromEntries(Object.entries(vitals).filter(([, v]) => v).map(([k, v]) => [k, Number(v)])),
      symptoms: (symptoms ?? []).map((code) => ({ code, note: code === 'other' ? otherNote.trim() || null : null })),
    }).then((r) => r.data),
    onSuccess: () => queries.invalidateQueries(),
  })
  const first = useRef(true)
  useEffect(() => { if (first.current) first.current = false; else heading.current?.focus() }, [step])
  if (submit.isSuccess) return <Done result={submit.data} number={number} />

  const choice = (selected: boolean) => cx('rounded-2xl border-2 bg-white text-left transition active:scale-[.98]', selected ? 'border-teal bg-[#f0f9f8]' : 'border-line hover:border-teal/50')
  const go = (to: number) => { setDirection(to > step ? 1 : -1); setStep(to) }
  const bp = Boolean(vitals.systolic) !== Boolean(vitals.diastolic)

  const steps: { title: string; hint?: string; ready: boolean; body: ReactNode }[] = [
    { title: 'How are you feeling compared with yesterday?', ready: condition !== null, body: (
      <div className="grid gap-3 sm:grid-cols-3" role="group" aria-label="Recovery">
        {([['better', 'Getting better', 1], ['same', 'About the same', 0], ['worse', 'Feeling worse', -1]] as const).map(([key, label, mood]) => (
          <button key={key} type="button" aria-pressed={condition === key} onClick={() => setCondition(key)} className={cx(choice(condition === key), 'flex items-center gap-4 p-4 sm:flex-col sm:py-7')}>
            <motion.span animate={{ scale: condition === key ? 1.12 : 1 }}><Face mood={mood} /></motion.span><span className="text-lg font-bold">{label}</span>
          </button>))}
      </div>) },
    { title: 'How strong is your pain right now?', hint: '0 means no pain. 10 is the worst pain you can imagine.', ready: pain !== null, body: (
      <div>
        <div className="flex flex-col items-center py-2" aria-hidden><Face mood={pain === null ? 0.2 : 1 - pain / 5} size={108} />
          <p className="mt-3 font-display text-5xl font-bold tabular-nums">{pain ?? '–'}</p><p className="h-6 text-muted">{pain === null ? 'Choose a number' : PAIN_WORDS[pain]}</p></div>
        <div role="group" aria-label="Pain from 0 to 10" className="mt-4 grid grid-cols-6 gap-2 sm:grid-cols-11">
          {PAIN_WORDS.map((label, value) => <button key={value} type="button" aria-pressed={pain === value} aria-label={`${value}, ${label}`} onClick={() => setPain(value)}
            className={cx('min-h-12 rounded-xl border-2 font-display text-lg font-bold transition', pain === value ? 'border-petrol bg-petrol text-white' : 'border-line bg-white hover:border-teal')}>{value}</button>)}
        </div>
      </div>) },
    ...(measurements.length ? [{ title: 'Your measurements', hint: 'Enter what you measured today. Leave a box empty if you could not measure it.', ready: !bp, body: (
      <div className="grid gap-4 sm:grid-cols-2">
        {measurements.map((m) => (
          <Input key={m.metric} type="number" inputMode="decimal" step={m.metric === 'temperature' ? '0.1' : '1'} min={m.min} max={m.max} optional={!m.required} value={vitals[m.metric] ?? ''}
            label={`${m.label} (${m.unit})`} onChange={(e) => setVitals({ ...vitals, [m.metric]: e.target.value })}
            hint={m.metric === 'systolic' ? 'The higher number on the monitor' : m.metric === 'diastolic' ? 'The lower number on the monitor' : undefined}
            error={bp && (m.metric === 'systolic' || m.metric === 'diastolic') && !vitals[m.metric] ? 'Enter both blood pressure numbers.' : null} />))}
      </div>) }] : []),
    { title: 'Do you have any of these today?', hint: 'Choose all that apply.', ready: symptoms !== null, body: (
      <div className="space-y-4">
        <div className="grid gap-2.5 sm:grid-cols-2" role="group" aria-label="Symptoms">
          {SYMPTOMS.map((code) => { const on = symptoms?.includes(code) ?? false; return (
            <button key={code} type="button" aria-pressed={on} onClick={() => setSymptoms(on ? symptoms!.filter((s) => s !== code) : [...(symptoms ?? []), code])} className={cx(choice(on), 'flex min-h-14 items-center gap-3 px-4 font-semibold')}>
              <span className={cx('grid size-6 place-items-center rounded-lg border-2', on ? 'border-teal bg-teal text-white' : 'border-[#9fb4b3]')}>{on && <Check className="size-4" strokeWidth={3} />}</span>{code === 'other' ? 'Something else' : words(code)}
            </button>) })}
          <button type="button" aria-pressed={symptoms?.length === 0} onClick={() => setSymptoms([])} className={cx(choice(symptoms?.length === 0), 'min-h-14 px-4 font-semibold')}>None of these</button>
        </div>
        {symptoms?.includes('other') && <Input label="What else have you noticed?" maxLength={300} value={otherNote} onChange={(e) => setOtherNote(e.target.value)} />}
        {redFlag && <UrgentHelp number={number} text={`This can need urgent care. If it is severe or getting worse, call ${number} now. Do not wait for a reply here.`} />}
      </div>) },
    ...(spec.has_medication ? [{ title: 'Did you take your medicine as prescribed?', ready: adherence !== null, body: (
      <div className="space-y-3" role="group" aria-label="Medicine">
        {[['taken', 'Yes, all of it'], ['partial', 'Some of it'], ['missed', 'No, I missed it']].map(([key, label]) => (
          <button key={key} type="button" aria-pressed={adherence === key} onClick={() => setAdherence(key)} className={cx(choice(adherence === key), 'flex min-h-16 w-full items-center gap-4 px-5 text-lg font-semibold')}>
            <span className={cx('grid size-6 place-items-center rounded-full border-2', adherence === key ? 'border-teal' : 'border-[#9fb4b3]')}>{adherence === key && <span className="size-3 rounded-full bg-teal" />}</span>{label}
          </button>))}
      </div>) }] : []),
    { title: 'Anything else for your care team?', ready: true, body: (
      <div className="space-y-5"><Textarea label="Comments" rows={4} maxLength={4000} value={comments} onChange={(e) => setComments(e.target.value)} />
        <Checkbox checked={contact} onChange={(e) => setContact(e.target.checked)} label="Please ask someone from my care team to contact me." /><FormError error={submit.error} /></div>) },
  ]
  const current = steps[step], last = step === steps.length - 1
  const next = (event: FormEvent) => { event.preventDefault(); if (!current.ready) return; if (last) submit.mutate(); else go(step + 1) }

  return (
    <form onSubmit={next} className="card overflow-hidden">
      <div className="h-1.5 bg-line" role="progressbar" aria-label="Check-in progress" aria-valuemin={1} aria-valuemax={steps.length} aria-valuenow={step + 1}><motion.div className="h-full rounded-r-full bg-teal" animate={{ width: `${((step + 1) / steps.length) * 100}%` }} transition={{ type: 'spring', bounce: 0, duration: 0.5 }} /></div>
      <div className="p-5 sm:p-8">
        <p className="text-sm font-semibold text-muted">Question {step + 1} of {steps.length}</p>
        <AnimatePresence mode="wait" initial={false}>
          <motion.div key={step} initial={{ opacity: 0, x: 28 * direction }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -28 * direction }} transition={{ duration: 0.18 }} className="min-h-80">
            <h1 ref={heading} tabIndex={-1} className="mt-1 text-2xl font-bold focus:outline-none sm:text-[28px]">{current.title}</h1>
            {current.hint && <p className="mt-1.5 text-muted">{current.hint}</p>}<div className="mt-6">{current.body}</div>
          </motion.div>
        </AnimatePresence>
        <div className="mt-8 flex justify-between gap-3 border-t border-line pt-5">
          {step > 0 ? <Button variant="secondary" onClick={() => go(step - 1)}><ArrowLeft className="size-4" />Back</Button> : <Link to="/" className="inline-flex min-h-11 items-center px-3 font-semibold text-muted hover:text-ink">Cancel</Link>}
          <Button type="submit" disabled={!current.ready} busy={submit.isPending}>{last ? 'Send check-in' : <>Next <ArrowRight className="size-4" /></>}</Button>
        </div>
      </div>
    </form>
  )
}

function Done({ result, number }: { result: Result; number: string }) {
  return (
    <div className="card p-6 text-center sm:p-10">
      {result.urgent_guidance && <div className="mb-8 text-left"><UrgentHelp text={result.urgent_guidance} number={number} /></div>}
      <motion.span initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ type: 'spring', bounce: 0.5 }} className="mx-auto grid size-20 place-items-center rounded-full bg-good text-white"><Check className="size-10" strokeWidth={3} aria-hidden /></motion.span>
      <h1 className="mt-5 text-3xl font-bold" role="status">Check-in sent</h1>
      <p className="mx-auto mt-2 max-w-md text-muted">{result.team_notified ? 'Your care team has been notified and will review what you reported.' : 'Your care team can see your update. Thank you for checking in.'}</p>
      <Link to="/" className="mt-7 inline-flex min-h-11 items-center rounded-xl bg-petrol px-6 font-semibold text-white hover:bg-petrol-soft">Back to home</Link>
    </div>
  )
}
