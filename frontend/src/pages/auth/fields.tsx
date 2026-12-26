import { Check, Eye, EyeOff } from 'lucide-react'
import { motion } from 'motion/react'
import { useId, useRef, useState, type ClipboardEvent, type KeyboardEvent } from 'react'
import { cx } from '@/components/ui'

const CHECKS: [string, (value: string) => boolean][] = [
  ['At least 10 characters', (v) => v.length >= 10],
  ['Letters with numbers or symbols', (v) => /[a-z]/i.test(v) && /[^a-z]/i.test(v)],
]
export const passwordOk = (value: string) => CHECKS.every(([, test]) => test(value))

export function PasswordInput({ label = 'Password', value, onChange, isNew }: { label?: string; value: string; onChange: (value: string) => void; isNew?: boolean }) {
  const id = useId()
  const [visible, setVisible] = useState(false)
  return (
    <div>
      <label htmlFor={id} className="mb-1.5 block text-sm font-semibold">{label}</label>
      <div className="relative">
        <input id={id} required maxLength={128} type={visible ? 'text' : 'password'} value={value} onChange={(e) => onChange(e.target.value)}
          autoComplete={isNew ? 'new-password' : 'current-password'} aria-describedby={isNew ? `${id}-rules` : undefined} className="control pr-12" />
        <button type="button" onClick={() => setVisible(!visible)} aria-label={visible ? 'Hide password' : 'Show password'}
          className="absolute right-1 top-1/2 grid size-10 -translate-y-1/2 place-items-center rounded-lg text-muted hover:text-ink">
          {visible ? <EyeOff className="size-5" /> : <Eye className="size-5" />}
        </button>
      </div>
      {isNew && (
        <ul id={`${id}-rules`} className="mt-2 space-y-1 text-sm">
          {CHECKS.map(([text, test]) => {
            const met = test(value)
            return (
              <li key={text} className={cx('flex items-center gap-2 transition-colors', met ? 'text-good' : 'text-muted')}>
                <span className={cx('grid size-4 place-items-center rounded-full border', met ? 'border-good bg-good text-white' : 'border-[#9fb4b3]')}>{met && <Check className="size-3" strokeWidth={3} />}</span>
                {text}
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

/** Six boxes that act as one field: type, paste, delete and arrow keys all work. */
export function CodeInput({ value, onChange, onComplete, invalid, disabled }: {
  value: string; onChange: (value: string) => void; onComplete?: (value: string) => void; invalid?: boolean; disabled?: boolean
}) {
  const boxes = useRef<(HTMLInputElement | null)[]>([])
  const digits = Array.from({ length: 6 }, (_, i) => value[i] ?? '')
  const update = (next: string, focus: number) => {
    const clean = next.replace(/\D/g, '').slice(0, 6)
    onChange(clean)
    boxes.current[Math.min(focus, 5)]?.focus()
    if (clean.length === 6 && clean !== value) onComplete?.(clean)
  }
  const type = (index: number, text: string) => {
    const typed = text.replace(/\D/g, '')
    if (!typed) return
    // Autofill and paste can deliver several digits at once.
    const fresh = typed.length > 1 && digits[index] ? typed.replace(digits[index], '') : typed
    const at = Math.min(index, value.length)
    update(value.slice(0, at) + fresh + value.slice(at + fresh.length), at + fresh.length)
  }
  const key = (index: number, event: KeyboardEvent) => {
    if (event.key === 'Backspace') {
      event.preventDefault()
      const at = digits[index] ? index : index - 1
      if (at >= 0) update(value.slice(0, at) + value.slice(at + 1), at)
    } else if (event.key === 'ArrowLeft') boxes.current[index - 1]?.focus()
    else if (event.key === 'ArrowRight') boxes.current[index + 1]?.focus()
  }
  const paste = (event: ClipboardEvent) => {
    event.preventDefault()
    const text = event.clipboardData.getData('text').replace(/\D/g, '')
    if (text) update(text, text.length)
  }
  return (
    <motion.div role="group" aria-label="Six-digit code" className="flex justify-between gap-2" animate={invalid ? { x: [0, -8, 8, -5, 5, 0] } : { x: 0 }} transition={{ duration: 0.35 }}>
      {digits.map((digit, index) => (
        <motion.input key={index} ref={(node) => { boxes.current[index] = node }} value={digit} disabled={disabled} inputMode="numeric"
          autoComplete={index === 0 ? 'one-time-code' : 'off'} aria-label={`Digit ${index + 1}`} aria-invalid={invalid || undefined} autoFocus={index === 0}
          onChange={(e) => type(index, e.target.value)} onKeyDown={(e) => key(index, e)} onPaste={paste} onFocus={(e) => e.target.select()}
          animate={{ scale: digit ? [1.08, 1] : 1 }} transition={{ duration: 0.18 }}
          className={cx('h-15 w-full min-w-0 rounded-xl border-2 bg-white text-center font-display text-2xl font-bold transition-colors focus:border-teal focus:outline-none focus:ring-3 focus:ring-teal/20',
            invalid ? 'border-urgent' : digit ? 'border-teal bg-[#f3faf9]' : 'border-[#9fb4b3]')} />
      ))}
    </motion.div>
  )
}
