import { lazy, Suspense } from 'react'
import Landing from './landing/Landing'
import { localDev } from './localDev'
import { PillLink } from './ui/Pill'
import { SiteFooter } from './ui/SiteFooter'
import { SiteHeader } from './ui/SiteHeader'
import { usePath } from './ui/navigation'
import UploadPage from './upload/UploadPage'

const AdminPage = lazy(() => import('./admin/AdminPage'))
const SyncPage = lazy(() => import('./sync/SyncPage'))
const StaffArea = lazy(() => import('./staff/StaffArea'))
const AccessPage = lazy(() => import('./staff/AccessPage'))
const SubmissionsPage = lazy(() => import('./staff/SubmissionsPage'))
const StaffHub = lazy(() => import('./staff/StaffHub'))
const Footage = lazy(() => import('./staff/Footage'))
const Review = lazy(() => import('./staff/Review'))
const StaffSync = lazy(() => import('./staff/Sync'))
const ReplayList = lazy(() => import('./replay/ReplayList'))
const ReplayPlayer = lazy(() => import('./replay/ReplayPlayer'))
const StaffReplay = lazy(() => import('./staff/Replay'))
const Wrapped = lazy(() => import('./wrapped/Wrapped'))

function Screen({ path }: { path: string }) {
  // Preserve the main-branch staff sync screen inside the redesigned router.
  const sync = path.match(/^\/e\/([^/]+)\/sync\/?$/)
  if (sync) return localDev ? <LocalOnlyNotice /> : <SyncPage hashtag={decodeURIComponent(sync[1])} />
  // The Events tab: published concerts and their replay.
  if (/^\/events\/?$/.test(path)) return <ReplayList />
  const replay = path.match(/^\/events\/([^/]+)\/?$/)
  if (replay) return <ReplayPlayer hashtag={decodeURIComponent(replay[1])} />
  // The fan upload page is /e/<hashtag>, the link behind each event's QR code.
  const upload = path.match(/^\/e\/([^/]+)\/?$/)
  if (upload) return <UploadPage hashtag={decodeURIComponent(upload[1])} />
  if (localDev && /^\/(?:admin|signup|staff\/(?:access|submissions|sync|replay))\/?$/.test(path)) return <LocalOnlyNotice />
  if (/^\/admin\/?$/.test(path)) return <AdminPage />
  if (/^\/staff\/footage\/?$/.test(path)) return <Footage />
  if (/^\/staff\/review\/?$/.test(path)) return <Review />
  if (/^\/staff\/sync\/?$/.test(path)) return <StaffSync />
  if (/^\/staff\/replay\/?$/.test(path)) return <StaffReplay />
  if (/^\/staff\/?$/.test(path)) return <StaffHub />
  if (/^\/staff\/access\/?$/.test(path)) return <AccessPage />
  if (/^\/staff\/submissions\/?$/.test(path)) return <SubmissionsPage />
  if (path === '/' || path === '') return <Landing />
  return <NotFound />
}

function LocalOnlyNotice() {
  return (
    <main className="page wrap not-found">
      <h1 className="display display-xl">Local preview</h1>
      <p className="lede">This section needs live services and is turned off in local development.</p>
      <PillLink to="/staff">Open the staff demo</PillLink>
    </main>
  )
}

function NotFound() {
  return (
    <main className="page wrap not-found">
      <h1 className="display display-xl">Wrong stage</h1>
      <p className="lede">There's nothing at this address.</p>
      <PillLink to="/">Back to the start</PillLink>
    </main>
  )
}

export default function App() {
  const path = usePath()

  // Wrapped is a full-screen story, without the site around it.
  if (/^\/w\/[^/]+\/?$/.test(path)) {
    return (
      <Suspense fallback={<div className="screen-loading" />}>
        <Wrapped />
      </Suspense>
    )
  }

  return (
    <>
      <SiteHeader />
      <Suspense fallback={<div className="screen-loading" />}>
        {!localDev && /^\/staff(?:\/|$)/.test(path)
          ? <StaffArea><Screen path={path} /></StaffArea>
          : <Screen path={path} />}
      </Suspense>
      <SiteFooter />
    </>
  )
}
