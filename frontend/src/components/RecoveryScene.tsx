import { motion, useReducedMotion } from 'motion/react'

/** The path from hospital to home. It draws itself as the sun comes up. */
const ROAD = 'M150 705 C 260 690 330 735 420 700 C 540 652 420 590 520 548 C 610 510 700 560 742 486 C 772 432 690 410 716 366'
const STOPS = [
  { x: 262, y: 706, day: 'Day 1', delay: 0.9 },
  { x: 487, y: 618, day: 'Day 5', delay: 1.6 },
  { x: 652, y: 531, day: 'Day 9', delay: 2.2 },
  { x: 716, y: 366, day: 'Day 14', delay: 2.9 },
]

export function RecoveryScene() {
  const still = useReducedMotion()
  const from = <T,>(value: T) => (still ? false : value)
  return (
    <svg viewBox="0 0 900 900" preserveAspectRatio="xMidYMid slice" className="absolute inset-0 size-full" role="img"
      aria-label="A winding path leads from a hospital, over hills at sunrise, to a house with lit windows.">
      <defs>
        <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#0f414a" /><stop offset=".38" stopColor="#3b7b80" /><stop offset=".62" stopColor="#f0b58f" /><stop offset=".78" stopColor="#ffd9bd" />
        </linearGradient>
        <radialGradient id="glow"><stop offset="0" stopColor="#fff3e2" /><stop offset=".35" stopColor="#ffd6b0" stopOpacity=".75" /><stop offset="1" stopColor="#ffc79b" stopOpacity="0" /></radialGradient>
        <linearGradient id="hill1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#6fa39f" /><stop offset="1" stopColor="#467f80" /></linearGradient>
        <linearGradient id="hill2" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#2f7274" /><stop offset="1" stopColor="#1b545a" /></linearGradient>
        <linearGradient id="hill3" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#14474f" /><stop offset="1" stopColor="#0a2c33" /></linearGradient>
      </defs>
      <rect width="900" height="900" fill="url(#sky)" />
      <motion.g initial={from({ y: 170, opacity: 0.4 })} animate={{ y: 0, opacity: 1 }} transition={{ duration: 3.4, ease: [0.2, 0.7, 0.2, 1] }}>
        <circle cx="590" cy="372" r="230" fill="url(#glow)" /><circle cx="590" cy="372" r="54" fill="#fff6e9" />
      </motion.g>
      <g fill="#fff" className="drift"><path d="M110 318q22-34 58-20 20-30 54-12 26-8 32 18 26 0 26 20H92z" opacity=".22" /><path d="M640 250q14-22 38-12 16-20 38-6 24-2 22 18H628z" opacity=".28" /></g>

      <path d="M0 470 Q 160 392 330 446 T 640 420 T 900 392 V900 H0Z" fill="url(#hill1)" />
      <g transform="translate(668 292)">
        <rect x="8" y="36" width="82" height="50" rx="3" fill="#fbf3ea" /><path d="M-2 40 49 2l51 38z" fill="#c9613a" />
        <rect x="74" y="6" width="11" height="24" fill="#a94d2b" />
        <motion.g fill="#ffcf7a" initial={from({ opacity: 0.1 })} animate={{ opacity: 1 }} transition={{ delay: 2.8, duration: 0.8 }}>
          <rect x="18" y="50" width="17" height="17" rx="2" /><rect x="64" y="50" width="17" height="17" rx="2" />
        </motion.g>
        <rect x="42" y="56" width="15" height="30" rx="2" fill="#17525a" />
      </g>
      <path d="M0 590 Q 190 520 400 560 T 900 500 V900 H0Z" fill="url(#hill2)" />
      <g fill="#0f4a51">{[[806, 520, 1], [842, 508, 1.3], [60, 578, 1.1], [104, 566, 0.8], [350, 556, 0.7]].map(([x, y, s]) => (
        <path key={x} transform={`translate(${x} ${y}) scale(${s})`} d="M0 0 14 -46 28 0z M10 0h8v10h-8z" />))}</g>
      <path d="M0 690 Q 210 640 440 706 T 900 640 V900 H0Z" fill="url(#hill3)" />

      <motion.path d={ROAD} fill="none" stroke="#fff" strokeOpacity=".22" strokeWidth="16" strokeLinecap="round"
        initial={from({ pathLength: 0 })} animate={{ pathLength: 1 }} transition={{ duration: 2.4, delay: 0.5, ease: 'easeInOut' }} />
      <motion.path d={ROAD} fill="none" stroke="#ffcfae" strokeWidth="5" strokeLinecap="round"
        initial={from({ pathLength: 0 })} animate={{ pathLength: 1 }} transition={{ duration: 2.4, delay: 0.5, ease: 'easeInOut' }} />
      {!still && <circle r="7" fill="#fff"><animateMotion dur="9s" begin="3.2s" repeatCount="indefinite" path={ROAD} calcMode="spline" keyTimes="0;1" keySplines=".4 0 .6 1" /></circle>}

      <g transform="translate(66 596)">
        <rect x="0" y="18" width="96" height="104" rx="5" fill="#eef5f3" /><rect x="26" y="0" width="44" height="30" rx="4" fill="#fff" />
        <path d="M44 6h8v7h7v7h-7v7h-8v-7h-7v-7h7z" fill="#0f7c7a" />
        {[0, 1, 2].flatMap((row) => [0, 1, 2].map((col) => <rect key={`${row}${col}`} x={13 + col * 26} y={40 + row * 21} width="16" height="12" rx="2" fill={(row + col) % 2 ? '#9cc7c5' : '#ffcf7a'} />))}
        <rect x="38" y="102" width="20" height="20" fill="#17525a" />
      </g>
      {STOPS.map((stop) => (
        <motion.g key={stop.day} initial={from({ opacity: 0, scale: 0.4 })} animate={{ opacity: 1, scale: 1 }} transition={{ delay: stop.delay, type: 'spring', bounce: 0.45 }} style={{ transformBox: 'fill-box', transformOrigin: 'center' }}>
          <circle cx={stop.x} cy={stop.y} r="9" fill="#fff" stroke="#0e3b43" strokeWidth="4" />
          <rect x={stop.x + 18} y={stop.y - 15} width="72" height="30" rx="15" fill="#0a2c33" fillOpacity=".78" />
          <text x={stop.x + 54} y={stop.y + 5.5} fill="#fff" fontSize="15" fontWeight="600" textAnchor="middle" fontFamily="Figtree Variable, sans-serif">{stop.day}</text>
        </motion.g>
      ))}
    </svg>
  )
}
