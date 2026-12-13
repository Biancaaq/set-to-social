import { useContext, useEffect, useState, type ReactNode } from 'react'
import { getEvents, type EventName } from '../admin/api'
import { localDev } from '../localDev'
import { canUsePipeline, canViewSubmissions, StaffAccessContext } from './staffAccessContext'
import { eventFromUrl, type StepId, withEvent } from './pipeline'
import type { Pipeline } from './usePipeline'
import { usePath } from '../ui/navigation'
import { Link } from '../ui/router'
import { StepStrip } from './StepStrip'
import './staff.css'

/** The heading, sub-navigation and, on the pipeline screens, the step strip shared by the staff screens. */
export function StaffShell({
  title,
  intro,
  scope = 'event',
  pipeline,
  step,
  compact = false,
  children,
}: {
  title: string
  intro?: string
  scope?: 'event' | 'project'
  /** The event's dashboard, for its name and the steps. */
  pipeline?: Pipeline
  /** The screen's place in the pipeline. */
  step?: StepId
  compact?: boolean
  children: ReactNode
}) {
  const access = useContext(StaffAccessContext)
  const path = usePath().replace(/\/$/, '')
  const hashtag = pipeline?.hashtag ?? eventFromUrl()
  const eventName = pipeline?.data?.event.name ?? (hashtag ? `#${hashtag.replace(/^#/, '')}` : 'Event workspace')
  const eventLink = (
    <Link to={withEvent('/staff', hashtag)} className="staff-event">
      {eventName}
    </Link>
  )
  const eventTools = canUsePipeline(access) ? [
    { to: '/staff/sync', label: 'Sync timeline' },
    { to: '/staff/replay', label: 'Replay' },
    { to: '/staff/wrapped', label: 'Wrapped' },
    { to: '/staff/uploads', label: 'All uploads' },
  ] : []
  const projectTools = []
  if (!localDev && access.kind === 'signed-in') {
    projectTools.push({ to: '/staff/overview', label: 'Live overview' })
    if (canViewSubmissions(access)) projectTools.push({ to: '/staff/submissions', label: 'Submissions' })
    if (access.session.can_manage_access) projectTools.push({ to: '/staff/access', label: 'Access' })
  }

  if (compact) {
    return (
      <main className="page staff staff-compact">
        <header className="wrap staff-compact-bar">
          <div className="staff-compact-event">
            {pipeline && canUsePipeline(access) ? <EventPicker hashtag={hashtag} path={path} single={eventLink} /> : eventLink}
          </div>
          <StepStrip data={pipeline?.data} current={step} path={path} event={hashtag} showSteps={canUsePipeline(access)} showEvent={false} />
          {(eventTools.length > 0 || projectTools.length > 0) && (
            <details className="staff-compact-more" onKeyDown={event => {
              if (event.key !== 'Escape' || !event.currentTarget.open) return
              event.currentTarget.open = false
              event.currentTarget.querySelector('summary')?.focus()
            }}>
              <summary>More</summary>
              <div className="staff-compact-menu">
                <StaffLinks label="Event tools" links={eventTools} path={path} event={hashtag} />
                <StaffLinks label="Project" links={projectTools} path={path} event={hashtag} />
              </div>
            </details>
          )}
        </header>
        <div className="wrap staff-body">
          <h1 className={canUsePipeline(access) ? 'sr-only' : 'display staff-title'}>{title}</h1>
          {children}
        </div>
      </main>
    )
  }

  return (
    <main className="page staff">
      <header className="wrap staff-bar">
        <div className="staff-workspace-head">
          <div className="staff-context">
            <span className="staff-context-label">Staff workspace</span>
            {scope === 'project' ? <span className="staff-event">Project</span> : (
              pipeline && canUsePipeline(access)
                ? <EventPicker hashtag={hashtag} path={path} single={eventLink} />
                : eventLink
            )}
          </div>
          {localDev && <span className="staff-local-badge">Local development</span>}
        </div>
        <div className="staff-navigation">
          <div className="staff-nav-group">
            <span className="staff-nav-label">Workflow</span>
            <StepStrip data={pipeline?.data} current={step} path={path} event={hashtag} showSteps={canUsePipeline(access)} />
          </div>
          <StaffLinks label="Event tools" links={eventTools} path={path} event={hashtag} />
          <StaffLinks label="Project" links={projectTools} path={path} event={hashtag} />
        </div>
      </header>
      <div className="wrap staff-body">
        <div className="staff-screen-heading">
          <h1 className="display staff-title">{title}</h1>
          {intro && <p className="muted">{intro}</p>}
        </div>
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

function StaffLinks({ label, links, path, event }: {
  label: string
  links: { to: string; label: string }[]
  path: string
  event: string
}) {
  if (!links.length) return null
  return (
    <div className="staff-nav-group">
      <span className="staff-nav-label">{label}</span>
      <nav className="staff-nav-links" aria-label={label}>
        {links.map((link) => (
          <Link key={link.to} to={withEvent(link.to, event)} aria-current={path === link.to ? 'page' : undefined}>
            {link.label}
          </Link>
        ))}
      </nav>
    </div>
  )
}
