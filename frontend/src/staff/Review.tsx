import { useContext, useState } from 'react'
import { cancelReview, type Dashboard, finishSelection, retrySelection } from '../admin/api'
import AdminReview, { type View } from '../admin/Review'
import { Pill, PillLink } from '../ui/Pill'
import { activeJobs, describeDraft, failedJobs, preparationText, withEvent } from './pipeline'
import { StaffGate } from './StaffGate'
import { StaffShell } from './StaffShell'
import { canEditPipeline, StaffAccessContext } from './staffAccessContext'
import { usePipeline, type Pipeline } from './usePipeline'

const message = (e: unknown) => (e instanceof Error ? e.message : 'Something went wrong.')

/** The Select step: the drafts, each to change and render. */
export default function Select() {
  const pipeline = usePipeline()
  const canEdit = canEditPipeline(useContext(StaffAccessContext))
  return (
    <StaffShell
      title="Select & Sync"
      intro="The drafts are prepared on their own. Swipe through their shots or pick from a list, then render."
      pipeline={pipeline}
      step="select"
    >
      <StaffGate pipeline={pipeline}>{(data) => <SelectBody data={data} canEdit={canEdit} pipeline={pipeline} />}</StaffGate>
    </StaffShell>
  )
}

type Open = { id: number; view: View }

/** The draft the address names, for example after a video was reopened. */
function openFromUrl(): Open | null {
  const id = Number(new URLSearchParams(window.location.search).get('draft'))
  return id ? { id, view: 'manual' } : null
}

function SelectBody({ data, canEdit, pipeline }: { data: Dashboard; canEdit: boolean; pipeline: Pipeline }) {
  const [asking, setAsking] = useState(false)
  const [error, setError] = useState('')
  const [open, setOpen] = useState(openFromUrl)
  const { drafts } = data
  const status = preparationText(data)
  const making = activeJobs(data).length

  function ask(action: Promise<unknown>) {
    setAsking(true)
    setError('')
    action
      .catch((e: unknown) => setError(message(e)))
      .finally(() => {
        setAsking(false)
        pipeline.refresh()
      })
  }

  return (
    <>
      {error && (
        <p className="select-error" role="alert">
          {error}
        </p>
      )}
      {!canEdit && <p className="muted">You have read-only access, so you can look but not choose.</p>}

      {status && (
        <div className="card step-note">
          <p role="status">
            {data.preparation.state !== 'failed' && <span className="spinner" aria-hidden />} {status}
          </p>
        </div>
      )}

      {making > 0 && (
        <div className="card step-note">
          <p role="status">
            <span className="spinner" aria-hidden /> {making === 1 ? 'A video is' : `${making} videos are`} being made.
          </p>
          <PillLink to={withEvent('/staff/video')} variant="violet" size="sm">
            Watch the progress
          </PillLink>
        </div>
      )}

      {failedJobs(data).map((job) => (
        <section key={job.id} className="card select-failed" aria-label="A video that failed">
          <h2 className="display display-m">It didn't work</h2>
          <p role="alert">{job.error ?? 'The video could not be made.'}</p>
          {canEdit && (
            <div className="select-row">
              {job.can_retry && (
                <Pill disabled={asking} onClick={() => ask(retrySelection(job.id).then(() => setOpen({ id: job.id, view: 'manual' })))}>
                  Choose again
                </Pill>
              )}
              <Pill variant="ghost" disabled={asking} onClick={() => ask(cancelReview(job.id))}>
                Discard
              </Pill>
              {job.can_retry && <span className="muted">Your choices were kept.</span>}
            </div>
          )}
        </section>
      ))}

      <section aria-labelledby="drafts-title" className="select-section">
        <h2 id="drafts-title" className="display display-m">
          Drafts <span className="muted">({drafts.length})</span>
        </h2>
        {drafts.length === 0 && !status && (
          <p className="muted" role="status">
            {data.blocked ?? 'There are no drafts now. New footage brings new ones.'}
          </p>
        )}
        <div className="select-choices">
          {drafts.map((draft, i) => (
            <div key={draft.id} className="card select-choice">
              <h3 className="display display-m">Draft {i + 1}</h3>
              <p className="muted">{describeDraft(draft)}</p>
              {canEdit && (
                <div className="select-row">
                  <Pill size="sm" variant="soft" aria-pressed={open?.id === draft.id && open.view === 'mix'} onClick={() => setOpen({ id: draft.id, view: 'mix' })}>
                    Swipe
                  </Pill>
                  <Pill size="sm" variant="soft" aria-pressed={open?.id === draft.id && open.view === 'manual'} onClick={() => setOpen({ id: draft.id, view: 'manual' })}>
                    Pick from a list
                  </Pill>
                  <Pill size="sm" disabled={asking} onClick={() => ask(finishSelection(draft.id))}>
                    Render
                  </Pill>
                </div>
              )}
            </div>
          ))}
        </div>
      </section>

      {canEdit && open && drafts.some((draft) => draft.id === open.id) && (
        <AdminReview
          key={`${open.id}-${open.view}`}
          renderId={open.id}
          initialView={open.view}
          onFinished={() => {
            setOpen(null)
            pipeline.refresh()
          }}
        />
      )}
    </>
  )
}
