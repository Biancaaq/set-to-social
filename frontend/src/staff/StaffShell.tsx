import type { ReactNode } from 'react'
import { EVENT } from '../demo/data'
import { usePath } from '../ui/navigation'
import { Link } from '../ui/router'
import './staff.css'

const TABS = [
  { to: '/staff', label: 'Event' },
  { to: '/staff/footage', label: 'Footage' },
  { to: '/staff/review', label: 'Review' },
]

/** The heading, demo-data notice and sub-navigation shared by the staff screens. */
export function StaffShell({
  title,
  intro,
  demo = true,
  actions,
  children,
}: {
  title: string
  intro: string
  /** Shows that the screen runs on sample data until its API exists. */
  demo?: boolean
  actions?: ReactNode
  children: ReactNode
}) {
  const path = usePath().replace(/\/$/, '')
  return (
    <main className="page staff">
      <div className="wrap staff-head">
        <div className="staff-head-copy">
          <p className="eyebrow">
            Staff · {EVENT.name} · #{EVENT.hashtag}
          </p>
          <h1 className="display display-xl">{title}</h1>
          <p className="lede">{intro}</p>
          {demo && <p className="demo-note">Sample data: this screen's API isn't built yet.</p>}
        </div>
        {actions && <div className="staff-head-actions">{actions}</div>}
      </div>
      <nav className="wrap staff-tabs" aria-label="Staff screens">
        {TABS.map((tab) => (
          <Link key={tab.to} to={tab.to} className="staff-tab" aria-current={path === tab.to ? 'page' : undefined}>
            {tab.label}
          </Link>
        ))}
      </nav>
      <div className="wrap staff-body">{children}</div>
    </main>
  )
}
