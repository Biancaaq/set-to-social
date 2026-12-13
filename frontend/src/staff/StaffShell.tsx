import { useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { getEvents, type EventName } from '../admin/api'
import { localDev } from '../localDev'
import { canUsePipeline, canViewSubmissions, StaffAccessContext } from './staffAccessContext'
import { eventFromUrl, type StepId, withEvent } from './pipeline'
import type { Pipeline } from './usePipeline'
import { usePath } from '../ui/navigation'
import { Link } from '../ui/router'
import { StepStrip } from './StepStrip'
import { useDismiss } from './useDismiss'
import './staff.css'

const TABS = [
  { to: '/staff', label: 'Event' },
  { to: '/staff/footage', label: 'Upload' },
  { to: '/staff/review', label: 'Select & Sync' },
  { to: '/staff/video', label: 'Video' },
  { to: '/staff/sync', label: 'Sync timeline' },
  { to: '/staff/replay', label: 'Replay' },
]

/** The heading, sub-navigation and, on the pipeline screens, the step strip shared by the staff screens. */
export function StaffShell({
  title,
  scope = 'event',
  pipeline,
  step,
  children,
}: {
  title: string
  scope?: 'event' | 'project'
  /** The event's dashboard, for its name and the steps. */
  pipeline?: Pipeline
  /** The screen's place in the pipeline. The steps name it, so its title is only read out. */
  step?: StepId
  children: ReactNode
}) {
  const access = useContext(StaffAccessContext)
  const path = usePath().replace(/\/$/, '')
  const hashtag = pipeline?.hashtag ?? eventFromUrl()
  const name = scope === 'project' ? 'Project' : (pipeline?.data?.event.name ?? 'Staff')
  // The bar already says it: the step's name, or the event's.
  const named = (step !== undefined && step !== 'sync') || title === name
  const eventLink = (
    <Link to={withEvent('/staff', hashtag)} className="staff-event" title={hashtag ? `#${hashtag}` : undefined}>
      {name}
    </Link>
  )
  return (
    <main className="page staff">
      <header className="wrap staff-bar">
        {pipeline && canUsePipeline(access) ? (
          <EventPicker hashtag={hashtag} path={path} single={eventLink} />
        ) : (
          eventLink
        )}
        {pipeline?.data && <StepStrip data={pipeline.data} current={step} />}
        <MoreMenu hashtag={hashtag} path={path} />
      </header>
      <div className="wrap staff-body">
        <h1 className={named ? 'sr-only' : 'display display-m staff-title'}>{title}</h1>
        {children}
      </div>
    </main>
  )
}

/** A choice of event once there is more than one, and until then the event's name. */
function EventPicker({ hashtag, path, single }: { hashtag: string; path: string; single: ReactNode }) {
  const [events, setEvents] = useState<EventName[]>([])
  useEffect(() => {
    const controller = new AbortController()
    void getEvents(controller.signal).then((result) => {
      if (!controller.signal.aborted) setEvents(result)
    }).catch(() => { /* Keep the current event if the list is unavailable. */ })
    return () => controller.abort()
  }, [])
  if (events.length < 2) return single
  return (
    <select
      className="staff-event-picker"
      aria-label="Staff event"
      value={hashtag}
      onChange={(event) => window.location.assign(withEvent(path, event.target.value))}
    >
      {!events.some((event) => event.hashtag === hashtag) && <option value={hashtag} disabled>Choose an event</option>}
      {events.map((event) => <option key={event.hashtag} value={event.hashtag}>{event.name}</option>)}
    </select>
  )
}

function MoreMenu({ hashtag, path }: { hashtag: string; path: string }) {
  const access = useContext(StaffAccessContext)
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const close = useCallback(() => setOpen(false), [])
  useDismiss(open, close, box)

  const screens = [
    { to: '/staff', label: 'Home' },
    { to: '/staff/sync', label: 'Sync timeline' },
  ]
  if (canUsePipeline(access)) screens.push({ to: '/staff/wrapped', label: 'Wrapped' })
  if (canViewSubmissions(access)) screens.push({ to: '/staff/uploads', label: 'All uploads' })
  if (!localDev && access.kind === 'signed-in') screens.push({ to: '/staff/overview', label: 'Live overview' })
  if (!localDev && canViewSubmissions(access)) screens.push({ to: '/staff/submissions', label: 'Submissions' })
  if (!localDev && access.kind === 'signed-in' && access.session.can_manage_access) {
    screens.push({ to: '/staff/access', label: 'Access' })
  }

  return (
    <div className="staff-menu" ref={box}>
      <button type="button" className="staff-menu-button" aria-expanded={open} onClick={() => setOpen(!open)}>
        More <span aria-hidden>▾</span>
      </button>
      {open && (
        <nav className="staff-menu-list" aria-label="More staff screens">
          {screens.map((screen) => (
            <Link
              key={screen.to}
              to={withEvent(screen.to, hashtag)}
              aria-current={path === screen.to ? 'page' : undefined}
              onClick={close}
            >
              {screen.label}
            </Link>
          ))}
        </nav>
      )}
    </div>
  )
}
