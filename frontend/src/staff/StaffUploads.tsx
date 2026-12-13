import { useContext } from 'react'
import { GoogleSignIn } from '../GoogleSignIn'
import { PillLink } from '../ui/Pill'
import { VideoCollection } from '../upload/VideoCollection'
import '../upload/UploadPage.css'
import { StaffShell } from './StaffShell'
import { canUsePipeline, StaffAccessContext } from './staffAccessContext'

export default function StaffUploads() {
  const access = useContext(StaffAccessContext)
  return (
    <StaffShell title="All uploads" intro="Review clips across all events, or jump back to an event’s upload and editing pipeline.">
      {access.kind === 'loading' && <p className="gate-wait" role="status">Checking your staff account.</p>}
      {(access.kind === 'signed-out' || access.kind === 'error') && (
        <section className="card gate">
          {access.kind === 'error' && <p role="alert">{access.message}</p>}
          <GoogleSignIn />
        </section>
      )}
      {access.kind === 'signed-in' && (canUsePipeline(access) ? (
        <section className="card staff-library">
          <VideoCollection key={access.session.email} scope="all" account={null} />
        </section>
      ) : (
        <section className="card gate">
          <p>Only staff admins and owners can see all uploads.</p>
          <PillLink to="/staff/overview" variant="ghost" size="sm">Open read-only live overview</PillLink>
        </section>
      ))}
    </StaffShell>
  )
}
