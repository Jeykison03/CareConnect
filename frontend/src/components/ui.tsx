import { useMutation, useQueryClient, type UseQueryResult } from '@tanstack/react-query'
import { AlertTriangle, Check, CheckCircle2, ChevronLeft, ChevronRight, CircleAlert, Info, LoaderCircle, Search, X, type LucideIcon } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { createContext, use, useCallback, useEffect, useId, useRef, useState, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from 'react'
import { errorMessage } from '@/lib/api'
import { initials } from '@/lib/format'
import type { Alert, Paged, Severity } from '@/lib/types'

export const cx = (...parts: (string | false | null | undefined)[]) => parts.filter(Boolean).join(' ')

// ---------- buttons ----------
const BUTTONS = {
  primary: 'bg-teal text-white hover:bg-teal-dark shadow-sm',
  dark: 'bg-petrol text-white hover:bg-petrol-soft',
  secondary: 'border border-[#9fb4b3] bg-white text-ink hover:border-teal hover:text-teal-dark',
  ghost: 'text-teal-dark hover:bg-teal-soft',
  danger: 'bg-urgent text-white hover:bg-[#941a23]',
}
export function Button({ variant = 'primary', busy, small, className, children, disabled, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: keyof typeof BUTTONS; busy?: boolean; small?: boolean
}) {
  return (
    <button type="button" disabled={disabled || busy} aria-busy={busy || undefined} {...rest}
      className={cx('inline-flex items-center justify-center gap-2 rounded-xl font-semibold transition active:scale-[.98] disabled:opacity-60 disabled:active:scale-100',
        small ? 'min-h-9 px-3 text-sm' : 'min-h-11 px-5 text-[15px]', BUTTONS[variant], className)}>
      {busy && <LoaderCircle className="size-4 animate-spin" aria-hidden />}
      {children}
    </button>
  )
}

// ---------- form fields ----------
interface FieldProps { label: string; hint?: string; error?: string | null }
function useField({ hint, error }: Omit<FieldProps, 'label'>) {
  const id = useId()
  return { id, 'aria-describedby': hint || error ? `${id}-help` : undefined, 'aria-invalid': error ? true : undefined }
}
function FieldShell({ id, label, hint, error, optional, children }: FieldProps & { id: string; optional: boolean; children: ReactNode }) {
  return (
    <div>
      <label htmlFor={id} className="mb-1.5 block text-sm font-semibold">
        {label}{optional && <span className="font-normal text-muted"> (optional)</span>}
      </label>
      {children}
      {(error || hint) && <p id={`${id}-help`} className={cx('mt-1.5 text-sm', error ? 'text-urgent' : 'text-muted')}>{error || hint}</p>}
    </div>
  )
}
export function Input({ label, hint, error, className, optional, ...rest }: FieldProps & { optional?: boolean } & InputHTMLAttributes<HTMLInputElement>) {
  const field = useField({ hint, error })
  return (
    <FieldShell {...{ id: field.id, label, hint, error }} optional={optional ?? (!rest.required && !rest.readOnly)}>
      <input {...field} {...rest} className={cx('control', className)} />
    </FieldShell>
  )
}
export function Textarea({ label, hint, error, className, ...rest }: FieldProps & TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const field = useField({ hint, error })
  return (
    <FieldShell {...{ id: field.id, label, hint, error }} optional={!rest.required}>
      <textarea rows={3} {...field} {...rest} className={cx('control', className)} />
    </FieldShell>
  )
}
export function Select({ label, hint, error, className, children, ...rest }: FieldProps & SelectHTMLAttributes<HTMLSelectElement>) {
  const field = useField({ hint, error })
  return (
    <FieldShell {...{ id: field.id, label, hint, error }} optional={!rest.required}>
      <select {...field} {...rest} className={cx('control', className)}>{children}</select>
    </FieldShell>
  )
}
export function Checkbox({ label, children, ...rest }: { label: ReactNode; children?: ReactNode } & InputHTMLAttributes<HTMLInputElement>) {
  return (
    <label className="flex cursor-pointer items-start gap-3 text-[15px] leading-snug">
      <input type="checkbox" {...rest} className="mt-0.5 size-5 shrink-0 accent-teal" />
      <span>{label}{children && <span className="mt-0.5 block text-sm text-muted">{children}</span>}</span>
    </label>
  )
}
export function SearchBox({ value, onChange, label }: { value: string; onChange: (value: string) => void; label: string }) {
  const [text, setText] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => text !== value && onChange(text), 300)
    return () => clearTimeout(timer)
  }, [text, value, onChange])
  return (
    <div className="relative min-w-52 flex-1 sm:max-w-xs">
      <Search className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-muted" aria-hidden />
      <input type="search" aria-label={label} placeholder={label} value={text} maxLength={80} onChange={(e) => setText(e.target.value)} className="control pl-10" />
    </div>
  )
}
export function Segments<T extends string>({ value, onChange, options, label }: { value: T; onChange: (value: T) => void; options: [T, string][]; label: string }) {
  const id = useId()
  return (
    <div role="group" aria-label={label} className="inline-flex max-w-full gap-1 overflow-x-auto rounded-xl bg-[#dfe9e7] p-1">
      {options.map(([key, text]) => (
        <button key={key} type="button" aria-pressed={key === value} onClick={() => onChange(key)}
          className={cx('relative min-h-9 whitespace-nowrap rounded-lg px-3.5 text-sm font-semibold', key === value ? 'text-ink' : 'text-muted hover:text-ink')}>
          {key === value && <motion.span layoutId={id} className="absolute inset-0 rounded-lg bg-white shadow-sm" transition={{ type: 'spring', bounce: 0.15, duration: 0.4 }} />}
          <span className="relative">{text}</span>
        </button>
      ))}
    </div>
  )
}

// ---------- status ----------
const TONES = {
  neutral: 'bg-[#e6eeec] text-[#3c575e]', good: 'bg-good-soft text-good', warning: 'bg-warn-soft text-warn',
  urgent: 'bg-urgent-soft text-urgent', teal: 'bg-teal-soft text-teal-dark',
}
export type Tone = keyof typeof TONES
export function Badge({ tone = 'neutral', icon: Icon, children }: { tone?: Tone; icon?: LucideIcon; children: ReactNode }) {
  return (
    <span className={cx('inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-[13px] font-semibold', TONES[tone])}>
      {Icon && <Icon className="size-3.5" aria-hidden />}{children}
    </span>
  )
}
export function SeverityBadge({ severity }: { severity: Severity | null }) {
  if (severity === 'urgent') return <Badge tone="urgent" icon={CircleAlert}>Urgent</Badge>
  if (severity === 'warning') return <Badge tone="warning" icon={AlertTriangle}>Needs review</Badge>
  if (severity === 'info') return <Badge icon={Info}>For information</Badge>
  return <Badge tone="good" icon={Check}>No open alerts</Badge>
}
export function AlertStatusBadge({ status }: { status: Alert['status'] }) {
  const map: Record<Alert['status'], [Tone, string]> = {
    open: ['neutral', 'New'], acknowledged: ['teal', 'In progress'], escalated: ['urgent', 'Escalated to doctor'], resolved: ['good', 'Resolved'],
  }
  return <Badge tone={map[status][0]}>{map[status][1]}</Badge>
}
export function ConditionBadge({ condition }: { condition: 'better' | 'same' | 'worse' }) {
  const map = { better: ['good', 'Getting better'], same: ['neutral', 'About the same'], worse: ['warning', 'Feeling worse'] } as const
  return <Badge tone={map[condition][0]}>{map[condition][1]}</Badge>
}
export function Avatar({ name, large }: { name: string; large?: boolean }) {
  return (
    <span aria-hidden className={cx('grid shrink-0 place-items-center rounded-full bg-teal-soft font-display font-bold text-teal-dark', large ? 'size-14 text-lg' : 'size-10 text-sm')}>
      {initials(name)}
    </span>
  )
}

// ---------- layout ----------
export function Card({ title, action, children, className, flush }: { title?: ReactNode; action?: ReactNode; children: ReactNode; className?: string; flush?: boolean }) {
  return (
    <section className={cx('card min-w-0', className)}>
      {title && (
        <header className="flex flex-wrap items-center justify-between gap-3 px-5 pt-5">
          <h2 className="text-lg font-bold">{title}</h2>{action}
        </header>
      )}
      <div className={flush ? 'pt-3' : 'p-5'}>{children}</div>
    </section>
  )
}
export function PageHead({ title, children, action }: { title: ReactNode; children?: ReactNode; action?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-[28px] font-bold leading-tight sm:text-3xl">{title}</h1>
        {children && <p className="mt-1.5 max-w-2xl text-muted">{children}</p>}
      </div>
      {action && <div className="flex flex-wrap gap-2">{action}</div>}
    </header>
  )
}
export function Stat({ label, value, tone, icon: Icon, index = 0 }: { label: string; value: number; tone?: 'urgent' | 'warning'; icon: LucideIcon; index?: number }) {
  const active = tone && value > 0
  return (
    <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: index * 0.05 }}
      className={cx('card flex items-center gap-4 p-4', active && tone === 'urgent' && 'border-urgent/40', active && tone === 'warning' && 'border-[#e2b45c]')}>
      <span className={cx('grid size-11 shrink-0 place-items-center rounded-xl', active ? TONES[tone] : 'bg-teal-soft text-teal-dark')}><Icon className="size-5" aria-hidden /></span>
      <div className="min-w-0">
        <div className="font-display text-2xl font-bold leading-none tabular-nums">{value}</div>
        <div className="mt-1 text-sm leading-tight text-muted">{label}</div>
      </div>
    </motion.div>
  )
}
export function Notice({ tone = 'teal', title, children, icon: Icon = Info }: { tone?: Tone; title?: string; children: ReactNode; icon?: LucideIcon }) {
  return (
    <div role={tone === 'urgent' ? 'alert' : undefined} className={cx('flex gap-3 rounded-xl px-4 py-3 text-[15px] leading-relaxed', TONES[tone])}>
      <Icon className="mt-0.5 size-5 shrink-0" aria-hidden />
      <div>{title && <strong className="block">{title}</strong>}{children}</div>
    </div>
  )
}
export const FormError = ({ error }: { error: unknown }) =>
  error ? <Notice tone="urgent" icon={CircleAlert}>{typeof error === 'string' ? error : errorMessage(error)}</Notice> : null

export function Empty({ icon: Icon = CheckCircle2, title, children }: { icon?: LucideIcon; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center px-6 py-10 text-center">
      <span className="mb-3 grid size-12 place-items-center rounded-full bg-teal-soft text-teal-dark"><Icon className="size-6" aria-hidden /></span>
      <p className="font-semibold">{title}</p>
      {children && <div className="mt-1 max-w-sm text-sm text-muted">{children}</div>}
    </div>
  )
}
export const Skeleton = ({ className = 'h-24' }: { className?: string }) => <div className={cx('skeleton rounded-2xl', className)} />

/** Loading, error and loaded states for a query, in one place. */
export function Load<T>({ query, children, skeleton }: { query: UseQueryResult<T>; children: (data: T) => ReactNode; skeleton?: ReactNode }) {
  if (query.isPending) return <div role="status" aria-label="Loading">{skeleton ?? <div className="space-y-3"><Skeleton /><Skeleton /></div>}</div>
  if (query.isError) {
    return (
      <div className="card flex flex-col items-center gap-3 p-8 text-center">
        <CircleAlert className="size-7 text-urgent" aria-hidden />
        <p>{errorMessage(query.error)}</p>
        <Button variant="secondary" onClick={() => query.refetch()}>Try again</Button>
      </div>
    )
  }
  return children(query.data)
}
export function Pager({ data, onPage }: { data: Paged<unknown>; onPage: (page: number) => void }) {
  const pages = Math.ceil(data.total / data.size)
  if (pages <= 1) return null
  return (
    <nav aria-label="Pages" className="flex items-center justify-between gap-3 border-t border-line px-5 py-3 text-sm text-muted">
      <span className="tabular-nums">{(data.page - 1) * data.size + 1} to {Math.min(data.page * data.size, data.total)} of {data.total}</span>
      <span className="flex gap-2">
        <Button small variant="secondary" aria-label="Previous page" disabled={data.page === 1} onClick={() => onPage(data.page - 1)}><ChevronLeft className="size-4" /></Button>
        <Button small variant="secondary" aria-label="Next page" disabled={data.page === pages} onClick={() => onPage(data.page + 1)}><ChevronRight className="size-4" /></Button>
      </span>
    </nav>
  )
}

// ---------- dialogs ----------
export function Modal({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null)
  const id = useId()
  useEffect(() => {
    const dialog = ref.current
    dialog?.showModal()
    return () => dialog?.close()
  }, [])
  return (
    <dialog ref={ref} aria-labelledby={id} onCancel={(e) => { e.preventDefault(); onClose() }}
      className={cx('m-auto max-h-[92dvh] w-[calc(100vw-24px)] overflow-y-auto rounded-2xl bg-white p-0 text-ink shadow-2xl', wide ? 'max-w-3xl' : 'max-w-lg')}>
      <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.2 }}>
        <header className="sticky top-0 z-10 flex items-center justify-between gap-4 border-b border-line bg-white px-5 py-4">
          <h2 id={id} className="text-xl font-bold">{title}</h2>
          <button type="button" onClick={onClose} aria-label="Close" className="grid size-10 place-items-center rounded-lg hover:bg-mist"><X className="size-5" /></button>
        </header>
        <div className="p-5">{children}</div>
      </motion.div>
    </dialog>
  )
}
export function Confirm({ title, children, action, danger, onConfirm, onClose }: {
  title: string; children: ReactNode; action: string; danger?: boolean; onConfirm: () => Promise<unknown>; onClose: () => void
}) {
  const run = useSave(onConfirm, { onDone: onClose })
  return (
    <Modal title={title} onClose={onClose}>
      <div className="space-y-4">
        <div className="text-muted">{children}</div>
        <FormError error={run.error} />
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button variant={danger ? 'danger' : 'primary'} busy={run.isPending} onClick={() => run.mutate(undefined)}>{action}</Button>
        </div>
      </div>
    </Modal>
  )
}

// ---------- toasts and saving ----------
const ToastContext = createContext<(text: string) => void>(() => {})
export const useToast = () => use(ToastContext)
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<{ id: number; text: string }[]>([])
  const next = useRef(0)
  const show = useCallback((text: string) => {
    const id = next.current++
    setToasts((all) => [...all, { id, text }])
    setTimeout(() => setToasts((all) => all.filter((t) => t.id !== id)), 4500)
  }, [])
  return (
    <ToastContext value={show}>
      {children}
      <div aria-live="polite" className="pointer-events-none fixed inset-x-0 bottom-24 z-50 flex flex-col items-center gap-2 px-4 md:bottom-8">
        <AnimatePresence>
          {toasts.map((toast) => (
            <motion.div key={toast.id} initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 8 }}
              className="flex items-center gap-2.5 rounded-xl bg-petrol px-4 py-3 text-[15px] font-medium text-white shadow-xl">
              <CheckCircle2 className="size-5 text-dawn" aria-hidden />{toast.text}
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </ToastContext>
  )
}
/** Save something, refresh everything on screen, and confirm it. */
export function useSave<V, R>(save: (value: V) => Promise<R>, { done, onDone }: { done?: string; onDone?: (result: R) => void } = {}) {
  const queries = useQueryClient(), toast = useToast()
  return useMutation({
    mutationFn: save,
    onSuccess: async (result) => {
      onDone?.(result)
      if (done) toast(done)
      await queries.invalidateQueries()
    },
  })
}
/** Form values as an object, leaving out empty fields. */
export function formValues(form: HTMLFormElement): Record<string, string> {
  return Object.fromEntries([...new FormData(form)].map(([k, v]) => [k, String(v).trim()]).filter(([, v]) => v !== ''))
}
