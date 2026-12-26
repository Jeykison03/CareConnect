import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bell, Building2, CalendarDays, ClipboardList, House, LayoutDashboard, LineChart, LogOut, Menu, MessageSquare, Pill, Route, ScrollText, Settings, TriangleAlert, UserRound, Users, UsersRound, X, type LucideIcon } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { api, get } from '@/lib/api'
import { useAuth, useUser } from '@/lib/auth'
import { ago, words } from '@/lib/format'
import type { Notification, Paged, Role } from '@/lib/types'
import { Logo } from '@/pages/auth/AuthLayout'
import { Avatar, cx, Empty } from './ui'

const NAV: Record<Role, [string, string, LucideIcon][]> = {
  admin: [['/', 'Overview', LayoutDashboard], ['/staff', 'Doctors and nurses', Users], ['/accounts', 'Patients and teams', UsersRound], ['/users', 'All accounts', UserRound], ['/hospitals', 'Hospitals', Building2], ['/audit', 'Audit log', ScrollText], ['/settings', 'Settings', Settings]],
  doctor: [['/', 'Overview', LayoutDashboard], ['/patients', 'My patients', UsersRound], ['/alerts', 'Alerts', TriangleAlert], ['/tasks', 'Tasks', ClipboardList], ['/appointments', 'Appointments', CalendarDays], ['/messages', 'Messages', MessageSquare]],
  nurse: [['/', 'Overview', LayoutDashboard], ['/patients', 'My patients', UsersRound], ['/alerts', 'Alerts', TriangleAlert], ['/tasks', 'Tasks', ClipboardList], ['/appointments', 'Appointments', CalendarDays], ['/messages', 'Messages', MessageSquare]],
  patient: [['/', 'Home', House], ['/recovery', 'My plan', Route], ['/progress', 'Progress', LineChart], ['/medication', 'Medication', Pill], ['/appointments', 'Appointments', CalendarDays], ['/messages', 'Messages', MessageSquare]],
}

function Bellbox() {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const queries = useQueryClient(), navigate = useNavigate()
  const { data } = useQuery({ queryKey: ['notifications'], queryFn: () => get<Paged<Notification> & { unread: number }>('/notifications', { size: 12 }), refetchInterval: 30_000 })
  const read = useMutation({
    mutationFn: (id?: string) => api.post('/notifications/read', null, { params: { notification_id: id } }),
    onSuccess: () => queries.invalidateQueries({ queryKey: ['notifications'] }),
  })
  useEffect(() => {
    if (!open) return
    const outside = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false) }
    const escape = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', outside)
    document.addEventListener('keydown', escape)
    return () => { document.removeEventListener('mousedown', outside); document.removeEventListener('keydown', escape) }
  }, [open])
  const unread = data?.unread ?? 0
  return (
    <div ref={box} className="relative">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} aria-label={`Notifications, ${unread} unread`} className="relative grid size-11 place-items-center rounded-xl border border-line bg-white hover:border-teal">
        <Bell className="size-5" aria-hidden />
        {unread > 0 && <motion.span key={unread} initial={{ scale: 0 }} animate={{ scale: 1 }} className="absolute -right-1.5 -top-1.5 grid h-5 min-w-5 place-items-center rounded-full bg-urgent px-1 text-xs font-bold text-white">{unread > 9 ? '9+' : unread}</motion.span>}
      </button>
      <AnimatePresence>
        {open && (
          <motion.div initial={{ opacity: 0, y: -6, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: -6 }} transition={{ duration: 0.15 }}
            className="fixed inset-x-3 top-18 z-40 origin-top-right rounded-2xl border border-line bg-white shadow-2xl sm:absolute sm:inset-x-auto sm:right-0 sm:top-13 sm:w-96">
            <div className="flex items-center justify-between border-b border-line px-4 py-3">
              <h2 className="font-bold">Notifications</h2>
              {unread > 0 && <button type="button" onClick={() => read.mutate(undefined)} className="text-sm font-semibold text-teal-dark hover:underline">Mark all as read</button>}
            </div>
            <ul className="max-h-[60dvh] overflow-y-auto">
              {data?.items.map((n) => (
                <li key={n.id} className="border-b border-line/60 last:border-0">
                  <button type="button" onClick={() => { if (!n.read_at) read.mutate(n.id); setOpen(false); if (n.link) navigate(n.link) }} className={cx('flex w-full gap-3 px-4 py-3 text-left hover:bg-mist', !n.read_at && 'bg-[#f3faf9]')}>
                    <span className={cx('mt-1.5 size-2.5 shrink-0 rounded-full', n.read_at ? 'bg-line' : n.severity === 'urgent' ? 'bg-urgent' : n.severity === 'warning' ? 'bg-[#e09a1a]' : 'bg-teal')} />
                    <span><span className="block text-[15px] font-semibold">{n.title}</span><span className="block text-sm text-muted">{n.body}</span><span className="text-[13px] text-muted">{ago(n.created_at)}</span></span>
                  </button>
                </li>
              ))}
            </ul>
            {data?.items.length === 0 && <Empty icon={Bell} title="Nothing new" />}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

function Page() {
  const { pathname } = useLocation()
  useEffect(() => { window.scrollTo(0, 0) }, [pathname])
  return <motion.div key={pathname} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25 }}><Outlet /></motion.div>
}
const Skip = () => <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-lg focus:bg-white focus:px-4 focus:py-2">Skip to content</a>

export function StaffShell() {
  const user = useUser(), { signOut } = useAuth()
  const [open, setOpen] = useState(false)
  const { pathname } = useLocation()
  useEffect(() => setOpen(false), [pathname])
  const menu = (id: string) => (
    <div className="flex h-full flex-col bg-petrol p-4 text-white">
      <div className="mb-7 flex items-center justify-between px-2 pt-2"><Logo light />
        <button type="button" onClick={() => setOpen(false)} aria-label="Close menu" className="grid size-10 place-items-center lg:hidden"><X className="size-5" /></button></div>
      <nav aria-label="Main" className="flex-1 space-y-1">
        {NAV[user.role].map(([to, label, Icon]) => (
          <NavLink key={to} to={to} end={to === '/'} className={({ isActive }) => cx('relative flex min-h-11 items-center gap-3 rounded-xl px-3.5 text-[15px] font-medium', isActive ? 'text-petrol' : 'text-white/85 hover:bg-white/10 hover:text-white')}>
            {({ isActive }) => <>{isActive && <motion.span layoutId={id} className="absolute inset-0 rounded-xl bg-white" transition={{ type: 'spring', bounce: 0.18, duration: 0.45 }} />}<Icon className="relative size-5" aria-hidden /><span className="relative">{label}</span></>}
          </NavLink>
        ))}
      </nav>
      <div className="flex items-center gap-3 border-t border-white/15 px-1 pt-4">
        <Avatar name={user.full_name} />
        <Link to="/profile" className="min-w-0 flex-1 hover:underline"><span className="block truncate font-semibold">{user.full_name}</span><span className="block text-sm text-white/75">{words(user.role)}</span></Link>
        <button type="button" onClick={signOut} aria-label="Sign out" title="Sign out" className="grid size-10 place-items-center rounded-lg hover:bg-white/10"><LogOut className="size-5" /></button>
      </div>
    </div>
  )
  return (
    <div className="min-h-dvh lg:pl-64">
      <Skip />
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 lg:block">{menu('nav-wide')}</aside>
      <AnimatePresence>
        {open && (
          <>
            <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={() => setOpen(false)} className="fixed inset-0 z-40 bg-petrol-deep/50 lg:hidden" />
            <motion.aside initial={{ x: '-100%' }} animate={{ x: 0 }} exit={{ x: '-100%' }} transition={{ type: 'tween', duration: 0.25 }} className="fixed inset-y-0 left-0 z-50 w-72 lg:hidden">{menu('nav-small')}</motion.aside>
          </>
        )}
      </AnimatePresence>
      <div className="sticky top-0 z-20 flex h-17 items-center justify-between gap-3 border-b border-line bg-mist/90 px-4 backdrop-blur sm:px-8">
        <button type="button" onClick={() => setOpen(true)} aria-label="Open menu" className="grid size-11 place-items-center rounded-xl border border-line bg-white lg:hidden"><Menu className="size-5" /></button>
        <p className="hidden text-sm text-muted sm:block">Research prototype with synthetic data. Not for clinical use.</p>
        <Bellbox />
      </div>
      <main id="main" className="mx-auto max-w-[1280px] px-4 py-7 sm:px-8"><Page /></main>
    </div>
  )
}

export function PatientShell() {
  const user = useUser(), { signOut } = useAuth()
  const items = NAV.patient
  return (
    <div className="min-h-dvh pb-24 md:pb-10">
      <Skip />
      <header className="sticky top-0 z-30 border-b border-line bg-white/95 backdrop-blur">
        <div className="mx-auto flex h-17 max-w-[1080px] items-center gap-2 px-4">
          <Link to="/" aria-label="Home" className="mr-auto"><span className="hidden sm:block"><Logo /></span><img src="/favicon.svg" alt="" className="size-9 sm:hidden" /></Link>
          <nav aria-label="Main" className="hidden lg:flex">
            {items.map(([to, label]) => (
              <NavLink key={to} to={to} end={to === '/'} className={({ isActive }) => cx('relative px-3 py-2 text-[15px] font-semibold', isActive ? 'text-teal-dark' : 'text-muted hover:text-ink')}>
                {({ isActive }) => <>{label}{isActive && <motion.span layoutId="patient-nav" className="absolute inset-x-3 -bottom-0.5 h-0.75 rounded-full bg-teal" />}</>}
              </NavLink>
            ))}
          </nav>
          <Bellbox />
          <Link to="/profile" aria-label="Your profile"><Avatar name={user.full_name} /></Link>
          <button type="button" onClick={signOut} aria-label="Sign out" title="Sign out" className="grid size-11 place-items-center rounded-xl text-muted hover:bg-mist hover:text-ink"><LogOut className="size-5" /></button>
        </div>
      </header>
      <main id="main" className="mx-auto max-w-[1080px] px-4 py-6 sm:py-8"><Page /></main>
      <nav aria-label="Main" className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-6 border-t border-line bg-white pb-[env(safe-area-inset-bottom)] lg:hidden">
        {items.map(([to, label, Icon]) => (
          <NavLink key={to} to={to} end={to === '/'} className={({ isActive }) => cx('flex min-h-16 flex-col items-center justify-center gap-1 text-[11px] font-semibold', isActive ? 'text-teal-dark' : 'text-muted')}>
            {({ isActive }) => <><span className={cx('rounded-full px-3 py-1 transition-colors', isActive && 'bg-teal-soft')}><Icon className="size-5" aria-hidden /></span>{to === '/appointments' ? 'Visits' : to === '/medication' ? 'Meds' : label}</>}
          </NavLink>
        ))}
      </nav>
    </div>
  )
}
