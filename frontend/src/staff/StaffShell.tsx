import { useContext, type ReactNode } from 'react'
import { localDev } from '../localDev'
import { canViewSubmissions, StaffAccessContext } from './staffAccessContext'
import { eventFromUrl, type StepId, withEvent } from './pipeline'
import type { Pipeline } from './usePipeline'
import { usePath } from '../ui/navigation'
import { Link } from '../ui/router'
import { StepStrip } from './StepStrip'
import './staff.css'

const TABS = [
  { to: '/staff', label: 'Event' },
  { to: '/staff/footage', label: 'Upload' },
  { to: '/staff/review', label: 'Select & Sync' },
  { to: '/staff/video', label: 'Video' },
  { to: '/staff/sync', label: 'Sync timeline' },
]

/** The heading, sub-navigation and, on the pipeline screens, the step strip shared by the staff screens. */
export function StaffShell({
  title,
  intro,
  scope = 'event',
  actions,
  pipeline,
  step,
  children,
}: {
  title: string
  intro: string
  scope?: 'event' | 'project'
  actions?: ReactNode
  /** The event's dashboard, for its name and the step strip. */
  pipeline?: Pipeline
  /** The pipeline step this screen is, which shows the step strip. */
  step?: StepId
  children: ReactNode
}) {
  const access = useContext(StaffAccessContext)
  const tabs = [...TABS]
  if (!localDev && canViewSubmissions(access)) tabs.push({ to: '/staff/submissions', label: 'Submissions' })
  if (!localDev && access.kind === 'signed-in' && access.session.can_manage_access) {
    tabs.push({ to: '/staff/access', label: 'Access' })
  }
  const path = usePath().replace(/\/$/, '')
  const hashtag = pipeline?.hashtag ?? eventFromUrl()
  const name = pipeline?.data?.event.name
  return (
    <main className="page staff">
      <div className="wrap staff-head">
        <div className="staff-head-copy">
          <p className="eyebrow">
            {scope === 'project' ? 'Staff · Project access' : ['Staff', name, hashtag && `#${hashtag}`].filter(Boolean).join(' · ')}
          </p>
          <h1 className="display display-xl">{title}</h1>
          <p className="lede">{intro}</p>
        </div>
        {actions && <div className="staff-head-actions">{actions}</div>}
      </div>
      <nav className="wrap staff-tabs" aria-label="Staff screens">
        {tabs.map((tab) => (
          <Link
            key={tab.to}
            to={withEvent(tab.to, hashtag)}
            className="staff-tab"
            aria-current={path === tab.to ? 'page' : undefined}
          >
            {tab.label}
          </Link>
        ))}
        {canViewSubmissions(access) && <Link to="/staff/uploads" className="staff-tab"
          aria-current={path === '/staff/uploads' ? 'page' : undefined}>All uploads</Link>}
      </nav>
      {pipeline?.data && step && <StepStrip data={pipeline.data} current={step} />}
      <div className="wrap staff-body">{children}</div>
    </main>
  )
}
