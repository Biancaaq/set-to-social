import { useContext, type ReactNode } from 'react'
import type { Dashboard } from '../admin/api'
import { GoogleSignIn } from '../GoogleSignIn'
import { Pill, PillLink } from '../ui/Pill'
import type { Pipeline } from './usePipeline'
import { canUsePipeline, StaffAccessContext } from './staffAccessContext'

/**
 * What a pipeline screen shows before its content: checking the account, signing in,
 * an account without access, and the first load of the event. Once the event is here,
 * it calls `children` with it.
 */
export function StaffGate({
  pipeline,
  children,
}: {
  pipeline: Pipeline
  children: (data: Dashboard) => ReactNode
}) {
  const access = useContext(StaffAccessContext)

  if (access.kind === 'loading') {
    return (
      <p className="gate-wait" role="status">
        <span className="spinner" aria-hidden /> Checking your account…
      </p>
    )
  }
  if (access.kind === 'signed-out' || access.kind === 'error') {
    return (
      <section className="card gate">
        {access.kind === 'error' ? (
          <p role="alert">{access.message}</p>
        ) : (
          <p>Sign in as staff to see this screen.</p>
        )}
        <GoogleSignIn />
      </section>
    )
  }
  if (!canUsePipeline(access)) {
    return (
      <section className="card gate">
        <p>This screen is for staff admins and owners.</p>
        <PillLink to="/staff/overview" variant="ghost" size="sm">Open read-only live overview</PillLink>
      </section>
    )
  }

  const { data, error, refresh } = pipeline
  if (!data) {
    return error ? (
      <section className="card gate">
        <p role="alert">{error}</p>
        <Pill size="sm" onClick={refresh}>
          Try again
        </Pill>
      </section>
    ) : (
      <p className="gate-wait" role="status">
        <span className="spinner" aria-hidden /> Loading the event…
      </p>
    )
  }
  return (
    <>
      {error && (
        <p className="gate-stale" role="alert">
          {error} Showing the last update.
        </p>
      )}
      {!data.worker.running && (
        <p className="gate-stale" role="alert">
          The background worker isn't running, so new uploads, drafts and videos are waiting.
        </p>
      )}
      {children(data)}
    </>
  )
}
