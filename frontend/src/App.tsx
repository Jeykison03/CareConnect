import { MapPinOff } from 'lucide-react'
import { MotionConfig } from 'motion/react'
import { lazy, Suspense, type ComponentType } from 'react'
import { Link, Navigate, Outlet, Route, Routes } from 'react-router'
import { PatientShell, StaffShell } from './components/Shell'
import { Empty, Skeleton } from './components/ui'
import { useAuth } from './lib/auth'
import { Activate } from './pages/auth/Activate'
import { AuthLayout } from './pages/auth/AuthLayout'
import { ForgotPassword } from './pages/auth/ForgotPassword'
import { Login } from './pages/auth/Login'
import { Register } from './pages/auth/Register'
import { VerifyEmail } from './pages/auth/VerifyEmail'

/** Each role downloads only its own pages. */
const page = <M extends Record<string, unknown>>(load: () => Promise<M>, name: keyof M) =>
  lazy(() => load().then((module) => ({ default: module[name] as ComponentType })))
const admin = () => import('./pages/admin/Admin'), work = () => import('./pages/clinical/Workspace'), records = () => import('./pages/patient/Records'), chat = () => import('./pages/Messages')
const AdminDashboard = page(admin, 'AdminDashboard'), StaffPage = page(admin, 'StaffPage'), AccountsPage = page(admin, 'AccountsPage'), UsersPage = page(admin, 'UsersPage'), HospitalsPage = page(admin, 'HospitalsPage'), AuditPage = page(admin, 'AuditPage'), SettingsPage = page(admin, 'SettingsPage')
const ClinicalDashboard = page(work, 'ClinicalDashboard'), PatientList = page(work, 'PatientList'), AlertsPage = page(work, 'AlertsPage'), TasksPage = page(work, 'TasksPage')
const PatientRecordPage = page(() => import('./pages/clinical/Record'), 'PatientRecordPage'), DischargePage = page(() => import('./pages/clinical/Discharge'), 'DischargePage')
const PatientHome = page(() => import('./pages/patient/Home'), 'PatientHome'), CheckInPage = page(() => import('./pages/patient/CheckInPage'), 'CheckInPage')
const PatientRecovery = page(records, 'PatientRecovery'), PatientProgress = page(records, 'PatientProgress'), PatientMedication = page(records, 'PatientMedication'), ProfilePage = page(records, 'ProfilePage')
const PatientMessages = page(chat, 'PatientMessages'), StaffMessages = page(chat, 'StaffMessages'), Appointments = page(() => import('./pages/Appointments'), 'Appointments')

const Waiting = () => <div role="status" aria-label="Loading" className="space-y-4"><Skeleton className="h-14" /><Skeleton className="h-64" /></div>
const Lazy = () => <Suspense fallback={<Waiting />}><Outlet /></Suspense>
const Missing = () => <div className="card"><Empty icon={MapPinOff} title="This page does not exist"><Link to="/" className="font-semibold text-teal-dark underline">Go to your start page</Link></Empty></div>

/** Hiding pages here is for convenience. The backend checks every request itself. */
export function App() {
  const { user, restoring } = useAuth()
  if (restoring) return <div className="grid min-h-dvh place-items-center" role="status" aria-label="Loading"><img src="/favicon.svg" alt="" className="size-14 animate-pulse" /></div>
  return (
    <MotionConfig reducedMotion="user">
      <Routes>
        {!user ? (
          <>
            <Route element={<AuthLayout />}>
              <Route path="/login" element={<Login />} /><Route path="/register" element={<Register />} /><Route path="/verify-email" element={<VerifyEmail />} />
              <Route path="/forgot-password" element={<ForgotPassword />} /><Route path="/activate" element={<Activate />} />
            </Route>
            <Route path="*" element={<Navigate to="/login" replace />} />
          </>
        ) : (
          <Route element={user.role === 'patient' ? <PatientShell /> : <StaffShell />}>
            <Route element={<Lazy />}>
              {user.role === 'admin' && <><Route index element={<AdminDashboard />} /><Route path="/staff" element={<StaffPage />} /><Route path="/accounts" element={<AccountsPage />} /><Route path="/users" element={<UsersPage />} /><Route path="/hospitals" element={<HospitalsPage />} /><Route path="/audit" element={<AuditPage />} /><Route path="/settings" element={<SettingsPage />} /></>}
              {(user.role === 'doctor' || user.role === 'nurse') && <><Route index element={<ClinicalDashboard />} /><Route path="/patients" element={<PatientList />} /><Route path="/patients/:id" element={<PatientRecordPage />} />{user.role === 'doctor' && <Route path="/patients/:id/discharge" element={<DischargePage />} />}<Route path="/alerts" element={<AlertsPage />} /><Route path="/tasks" element={<TasksPage />} /><Route path="/messages" element={<StaffMessages />} /></>}
              {user.role === 'patient' && <><Route index element={<PatientHome />} /><Route path="/check-in" element={<CheckInPage />} /><Route path="/recovery" element={<PatientRecovery />} /><Route path="/progress" element={<PatientProgress />} /><Route path="/medication" element={<PatientMedication />} /><Route path="/messages" element={<PatientMessages />} /></>}
              {user.role !== 'admin' && <Route path="/appointments" element={<Appointments />} />}
              <Route path="/profile" element={<ProfilePage />} />
              {['/login', '/register', '/verify-email', '/forgot-password', '/activate'].map((path) => <Route key={path} path={path} element={<Navigate to="/" replace />} />)}
              <Route path="*" element={<Missing />} />
            </Route>
          </Route>
        )}
      </Routes>
    </MotionConfig>
  )
}
