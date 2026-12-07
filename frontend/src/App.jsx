import { Suspense, lazy, useEffect, useState } from 'react'
import { BrowserRouter, Link, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { ConfirmDeleteHost } from './components/ConfirmDelete'
import Layout from './components/Layout'
import { Spinner } from './components/ui'
import api from './lib/api'
import { AuthProvider, MEDIA_ROLES, isFieldWorker, useAuth } from './lib/auth'
import { LanguageProvider, t } from './lib/i18n'
import Home from './pages/Home'
import Login from './pages/Login'

function WakingBanner() {
  const [waking, setWaking] = useState(false)

  useEffect(() => {
    // Eagerly ping backend on initial page load to start Render spin-up immediately
    api.get('/health').catch(() => {})

    function handleWaking(event) {
      setWaking(Boolean(event.detail?.waking))
    }

    window.addEventListener('kvp:backend-waking', handleWaking)
    return () => window.removeEventListener('kvp:backend-waking', handleWaking)
  }, [])

  if (!waking) return null

  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed top-3 left-1/2 -translate-x-1/2 z-[100] max-w-[92vw] sm:max-w-md px-4 py-2.5 rounded-xl bg-amber-600 text-white text-xs sm:text-sm font-medium shadow-2xl flex items-center gap-2.5"
    >
      <span className="relative flex h-2.5 w-2.5 shrink-0">
        <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-white opacity-75"></span>
        <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-white"></span>
      </span>
      <span>{t('Connecting to the backend please wait')}</span>
    </div>
  )
}

// Pages load on demand to keep the first download small on mobile data.
const AuditLog = lazy(() => import('./pages/AuditLog'))
const VolunteerAttendance = lazy(() => import('./pages/VolunteerAttendance'))
const CaseDetail = lazy(() => import('./pages/CaseDetail'))
const Cases = lazy(() => import('./pages/Cases'))
const Contacts = lazy(() => import('./pages/Contacts'))
const Dashboard = lazy(() => import('./pages/Dashboard'))
const VolunteerCheckIn = lazy(() => import('./pages/VolunteerCheckIn'))
const VolunteerFieldRecords = lazy(() => import('./pages/VolunteerFieldRecords'))
const VolunteerContacts = lazy(() => import('./pages/VolunteerContacts'))
const VolunteerReports = lazy(() => import('./pages/VolunteerReports'))
const VolunteerGroupDetail = lazy(() => import('./pages/VolunteerGroupDetail'))
const EventDetail = lazy(() => import('./pages/EventDetail'))
const Events = lazy(() => import('./pages/Events'))
const ExternalGirls = lazy(() => import('./pages/ExternalGirls'))
const FieldRecords = lazy(() => import('./pages/FieldRecords'))
const GirlDetail = lazy(() => import('./pages/GirlDetail'))
const Girls = lazy(() => import('./pages/Girls'))
const Children = lazy(() => import('./pages/Children'))
const MasterData = lazy(() => import('./pages/MasterData'))
const MediaLibrary = lazy(() => import('./pages/MediaLibrary'))
const Messages = lazy(() => import('./pages/Messages'))
const Notifications = lazy(() => import('./pages/Notifications'))
const Reports = lazy(() => import('./pages/Reports'))
const Settings = lazy(() => import('./pages/settings/Settings'))
const Users = lazy(() => import('./pages/Users'))
const VillageDetail = lazy(() => import('./pages/VillageDetail'))
const Villages = lazy(() => import('./pages/Villages'))
const VolunteerDetail = lazy(() => import('./pages/VolunteerDetail'))
const Volunteers = lazy(() => import('./pages/Volunteers'))

function Protected({ children }) {
  const { user, loading } = useAuth()
  const location = useLocation()
  if (loading) return <Spinner />
  if (!user) {
    // The bare app address goes to the public home page; any other page asks to log in and
    // comes back to that page afterwards.
    if (location.pathname === '/') return <Navigate to="/home" replace />
    return <Navigate to="/login" replace state={{ from: location }} />
  }
  return children
}

function NotFound() {
  return (
    <div className="mx-auto max-w-md py-16 text-center">
      <div className="text-5xl font-bold text-gray-300">404</div>
      <h1 className="mt-3 text-lg font-semibold text-gray-900">{t('Page not found')}</h1>
      <p className="mt-1 text-sm text-gray-500">{t('This address does not exist. Check the link, or go back to the dashboard.')}</p>
      <Link to="/" className="mt-5 inline-block rounded-lg bg-brand-700 px-4 py-2 text-sm font-medium text-white hover:bg-brand-800">{t('Go to dashboard')}</Link>
    </div>
  )
}

function RoleHome() {
  const { user } = useAuth()
  return user?.role === 'volunteer' ? <VolunteerCheckIn /> : <Dashboard />
}

function RoleSwitch({ stakeholder, volunteer }) {
  const { user } = useAuth()
  return user?.role === 'volunteer' ? volunteer : stakeholder
}

function AdminOnly({ children }) {
  const { user } = useAuth()
  return (user?.role === 'admin_1' || user?.role === 'admin_2' || user?.role === 'super_admin' || user?.role === 'admin' || user?.role === 'stakeholder') ? children : <Navigate to="/" replace />
}

function SuperAdminOnly({ children }) {
  const { user } = useAuth()
  return (user?.role === 'super_admin' || user?.role === 'stakeholder') ? children : <Navigate to="/" replace />
}

const StakeholderOnly = AdminOnly

/** Super Admin and Admin-1 only (not Admin-2, not volunteers). */
function SuperAdminOrAdmin1({ children }) {
  const { user } = useAuth()
  return MEDIA_ROLES.includes(user?.role) ? children : <Navigate to="/" replace />
}

/** Volunteers and admins who kept their villages (their own field work pages). */
function FieldWorkerOnly({ children }) {
  const { user } = useAuth()
  return isFieldWorker(user) ? children : <Navigate to="/" replace />
}

export default function App() {
  return (
    <AuthProvider>
      <LanguageProvider>
      <BrowserRouter>
        <WakingBanner />
        <ConfirmDeleteHost />
        <Suspense fallback={<Spinner />}>
        <Routes>
          <Route path="/home" element={<Home />} />
          <Route path="/login" element={<Login />} />
          <Route path="/signup" element={<Login />} />
          <Route path="/register" element={<Login />} />
          <Route
            element={
              <Protected>
                <Layout />
              </Protected>
            }
          >
            <Route index element={<RoleHome />} />
            <Route path="girls" element={<RoleSwitch stakeholder={<Girls />} volunteer={<Girls />} />} />
            <Route path="children" element={<StakeholderOnly><Children /></StakeholderOnly>} />
            <Route path="girls/:id" element={<StakeholderOnly><GirlDetail /></StakeholderOnly>} />
            <Route path="external-girls" element={<StakeholderOnly><ExternalGirls /></StakeholderOnly>} />
            <Route path="cases" element={<StakeholderOnly><Cases /></StakeholderOnly>} />
            <Route path="cases/:id" element={<StakeholderOnly><CaseDetail /></StakeholderOnly>} />
            <Route path="events" element={<Events />} />
            <Route path="events/:id" element={<EventDetail />} />
            <Route path="field" element={<RoleSwitch stakeholder={<FieldRecords />} volunteer={<VolunteerFieldRecords />} />} />
            <Route path="volunteers" element={<StakeholderOnly><Volunteers /></StakeholderOnly>} />
            <Route path="volunteers/:id" element={<StakeholderOnly><VolunteerDetail /></StakeholderOnly>} />
            <Route path="users" element={<StakeholderOnly><Users /></StakeholderOnly>} />
            <Route path="master" element={<StakeholderOnly><MasterData /></StakeholderOnly>} />
            <Route path="villages" element={<StakeholderOnly><Villages /></StakeholderOnly>} />
            <Route path="villages/:id" element={<StakeholderOnly><VillageDetail /></StakeholderOnly>} />
            <Route path="media" element={<SuperAdminOrAdmin1><MediaLibrary /></SuperAdminOrAdmin1>} />
            <Route path="groups/:id" element={<VolunteerGroupDetail />} />
            <Route path="contacts" element={<RoleSwitch stakeholder={<Contacts />} volunteer={<VolunteerContacts />} />} />
            <Route path="reports" element={<RoleSwitch stakeholder={<Reports />} volunteer={<VolunteerReports />} />} />
            <Route path="my/field" element={<FieldWorkerOnly><VolunteerFieldRecords /></FieldWorkerOnly>} />
            <Route path="my/reports" element={<FieldWorkerOnly><VolunteerReports /></FieldWorkerOnly>} />
            <Route path="notifications" element={<Notifications />} />
            <Route path="messages" element={<StakeholderOnly><Messages /></StakeholderOnly>} />
            <Route path="settings" element={<SuperAdminOnly><Settings /></SuperAdminOnly>} />
            <Route path="audit" element={<StakeholderOnly><AuditLog /></StakeholderOnly>} />
            <Route path="attendance" element={<StakeholderOnly><VolunteerAttendance /></StakeholderOnly>} />
            <Route path="*" element={<NotFound />} />
          </Route>
        </Routes>
        </Suspense>
      </BrowserRouter>
      </LanguageProvider>
    </AuthProvider>
  )
}
