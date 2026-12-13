import { lazy, Suspense, useEffect } from 'react'
import Landing from './landing/Landing'
import { localDev } from './localDev'
import { PillLink } from './ui/Pill'
import { SiteFooter } from './ui/SiteFooter'
import { SiteHeader } from './ui/SiteHeader'
import { usePath } from './ui/navigation'
import UploadPage from './upload/UploadPage'

const SyncPage = lazy(() => import('./sync/SyncPage'))
const StaffArea = lazy(() => import('./staff/StaffArea'))
const AccessPage = lazy(() => import('./staff/AccessPage'))
const SubmissionsPage = lazy(() => import('./staff/SubmissionsPage'))
const StaffHub = lazy(() => import('./staff/StaffHub'))
const StaffOverview = lazy(() => import('./staff/Overview'))
const WrappedSettings = lazy(() => import('./staff/WrappedSettings'))
const Footage = lazy(() => import('./staff/Footage'))
const Review = lazy(() => import('./staff/Review'))
const StaffSync = lazy(() => import('./staff/Sync'))
const ReplayList = lazy(() => import('./replay/ReplayList'))
const ReplayPlayer = lazy(() => import('./replay/ReplayPlayer'))
const StaffReplay = lazy(() => import('./staff/Replay'))
const StaffUploads = lazy(() => import('./staff/StaffUploads'))
const VideoPage = lazy(() => import('./staff/VideoPage'))
const Wrapped = lazy(() => import('./wrapped/Wrapped'))
const LiveWrapped = lazy(() => import('./wrapped/LiveWrapped'))
const MyVideos = lazy(() => import('./upload/MyVideos'))

function Screen({ path }: { path: string }) {
  // Preserve the main-branch staff sync screen inside the redesigned router.
  const sync = path.match(/^\/e\/([^/]+)\/sync\/?$/)
  if (sync) return <SyncPage hashtag={decodeURIComponent(sync[1])} />
  // The Events tab: published concerts and their replay.
  if (/^\/events\/?$/.test(path)) return <ReplayList />
  const replay = path.match(/^\/events\/([^/]+)\/?$/)
  if (replay) return <ReplayPlayer hashtag={decodeURIComponent(replay[1])} />
  // The fan upload page is /e/<hashtag>, the link behind each event's QR code.
  const upload = path.match(/^\/e\/([^/]+)\/?$/)
  if (upload) return <UploadPage key={upload[1]} hashtag={decodeURIComponent(upload[1])} />
  if (localDev && /^\/(?:signup|staff\/(?:access|submissions))\/?$/.test(path)) return <LocalOnlyNotice />
  if (/^\/my-videos\/?$/.test(path)) return localDev ? <LocalOnlyNotice /> : <MyVideos />
  if (/^\/staff\/overview\/?$/.test(path)) return <StaffOverview />
  if (/^\/staff\/wrapped\/?$/.test(path)) return <WrappedSettings />
  if (/^\/staff\/footage\/?$/.test(path)) return <Footage />
  if (/^\/staff\/uploads\/?$/.test(path)) return <StaffUploads />
  if (/^\/staff\/review\/?$/.test(path)) return <Review />
  if (/^\/staff\/sync\/?$/.test(path)) return <StaffSync />
  if (/^\/staff\/replay\/?$/.test(path)) return <StaffReplay />
  if (/^\/staff\/video\/?$/.test(path)) return <VideoPage />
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
      <PillLink to="/staff">Open the staff area</PillLink>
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

function LegacyStaffRedirect() {
  useEffect(() => window.location.replace('/staff' + window.location.search), [])
  return <div className="screen-loading" />
}

export default function App() {
  const path = usePath()
  if (/^\/admin\/?$/.test(path)) return <LegacyStaffRedirect />

  if (/^\/events\/[^/]+\/?$/.test(path)) {
    return <Suspense fallback={<div className="screen-loading" />}><Screen path={path} /></Suspense>
  }

  // Wrapped is a full-screen story, without the site around it.
  const wrapped = path.match(/^\/w\/([a-zA-Z0-9_-]+)\/?$/)
  if (wrapped) {
    return (
      <Suspense fallback={<div className="screen-loading" />}>
        {wrapped[1] === 'festival' ? <Wrapped /> : <LiveWrapped key={wrapped[1]} hashtag={wrapped[1]} />}
      </Suspense>
    )
  }

  return (
    <>
      <SiteHeader />
      <Suspense fallback={<div className="screen-loading" />}>
        {/^\/staff(?:\/|$)/.test(path)
          ? <StaffArea><Screen path={path} /></StaffArea>
          : <Screen path={path} />}
      </Suspense>
      <SiteFooter />
    </>
  )
}
