import { Home } from 'lucide-react'
import { motion, useReducedMotion } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import type { Episode } from '@/lib/types'

/** The patient's own road home: one dot per day, filled when they checked in. */
export function RecoveryPath({ episode, daysDone }: { episode: Episode; daysDone: number[] }) {
  const box = useRef<HTMLDivElement>(null)
  const still = useReducedMotion()
  const [width, setWidth] = useState(720)
  useEffect(() => {
    if (!box.current || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(260, entry.contentRect.width)))
    observer.observe(box.current)
    return () => observer.disconnect()
  }, [])

  const height = 132, left = 14, right = width - 46
  const point = (t: number) => ({
    x: left + (right - left) * t,
    y: 104 - 66 * (t * t * (3 - 2 * t)) + 9 * Math.sin(t * Math.PI * 3),
  })
  const line = (end: number) => Array.from({ length: 61 }, (_, i) => point((i / 60) * end))
    .map((p, i) => `${i ? 'L' : 'M'}${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ')
  const total = episode.total_days, at = (day: number) => (total > 1 ? (day - 1) / (total - 1) : 1)
  const done = new Set(daysDone), finished = episode.status === 'completed'
  const today = finished ? total : episode.day
  const radius = Math.min(6.5, Math.max(2.5, (right - left) / total / 3.2))
  const home = point(1)

  return (
    <div ref={box}>
      <svg width="100%" height={height} viewBox={`0 0 ${width} ${height}`} role="img"
        aria-label={`Day ${today} of ${total}. Checked in on ${done.size} ${done.size === 1 ? 'day' : 'days'}.`}>
        <path d={line(1)} fill="none" stroke="#fff" strokeOpacity=".22" strokeWidth="4" strokeLinecap="round" strokeDasharray="1 9" />
        <motion.path d={line(at(today))} fill="none" stroke="#ffb98f" strokeWidth="4" strokeLinecap="round"
          initial={still ? false : { pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 1.4, ease: 'easeOut' }} />
        {Array.from({ length: total }, (_, i) => i + 1).map((day) => {
          const p = point(at(day)), checked = done.has(day)
          return (
            <motion.g key={day} initial={still ? false : { opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.3 + (day / total) * 0.9 }}>
              {day === today && !finished && <circle cx={p.x} cy={p.y} r="9" fill="#ffb98f" className="ping-soft" />}
              <circle cx={p.x} cy={p.y} r={day === today && !finished ? 9 : radius} strokeWidth="2.5"
                fill={checked ? '#fff' : '#0e3b43'} stroke={checked ? '#fff' : day <= today ? '#ffb98f' : '#6f9196'} />
            </motion.g>
          )
        })}
        <g transform={`translate(${home.x + 12} ${home.y - 14})`}>
          <rect width="28" height="28" rx="9" fill={finished ? '#ffb98f' : '#1c525b'} /><Home x="6" y="6" width="16" height="16" color={finished ? '#0e3b43' : '#fff'} />
        </g>
      </svg>
      <ul className="mt-1 flex flex-wrap gap-x-5 gap-y-1 text-[13px] text-white/80">
        <li className="flex items-center gap-1.5"><span className="size-2.5 rounded-full bg-white" />Checked in</li>
        <li className="flex items-center gap-1.5"><span className="size-2.5 rounded-full border-2 border-dawn" />No check-in</li>
        <li className="flex items-center gap-1.5"><span className="size-2.5 rounded-full border-2 border-[#6f9196]" />Still to come</li>
      </ul>
    </div>
  )
}
