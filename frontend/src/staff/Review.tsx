import { useContext, useState } from 'react'
import { type Dashboard, type Mode, requestVideo, retrySelection } from '../admin/api'
import AdminReview from '../admin/Review'
import { navigate } from '../ui/navigation'
import { Pill, PillLink } from '../ui/Pill'
import { Link } from '../ui/router'
import { jobPhase, withEvent } from './pipeline'
import { StaffGate } from './StaffGate'
import { StaffShell } from './StaffShell'
import { canEditPipeline, StaffAccessContext } from './staffAccessContext'
import { usePipeline, type Pipeline } from './usePipeline'

const message = (e: unknown) => (e instanceof Error ? e.message : 'Something went wrong.')

const CHOICES: { mode: Mode; title: string; text: string }[] = [
  { mode: 'mix', title: 'Swipe', text: 'Go through the best segments one by one. Swipe right to keep one, left to skip it.' },
  { mode: 'manual', title: 'Pick from a list', text: 'See every option for each slot of the video and choose one.' },
  { mode: 'auto', title: 'Automatic', text: 'It picks every camera for you. No choosing.' },
]

/** The Select step: choose the segments of the video, or let it choose. */
export default function Select() {
  const pipeline = usePipeline()
  const canEdit = canEditPipeline(useContext(StaffAccessContext))
  return (
    <StaffShell
      title="Select & Sync"
      intro="Choose which shots go in the video: swipe through them, pick from a list, or let it decide."
      pipeline={pipeline}
      step="select"
    >
      <StaffGate pipeline={pipeline}>{(data) => <SelectBody data={data} canEdit={canEdit} pipeline={pipeline} />}</StaffGate>
    </StaffShell>
  )
}

function SelectBody({ data, canEdit, pipeline }: { data: Dashboard; canEdit: boolean; pipeline: Pipeline }) {
  const [asking, setAsking] = useState(false)
  const [error, setError] = useState('')
  const { job } = data
  const phase = jobPhase(job)
  const toVideo = () => navigate(withEvent('/staff/video'))

  function start(mode: Mode) {
    if (phase === 'review' && !window.confirm('Starting a new one drops the segments you are choosing from. Continue?')) return
    setAsking(true)
    setError('')
    requestVideo(data.event.hashtag, mode)
      .then(() => {
        pipeline.refresh()
        if (mode === 'auto') toVideo()
      })
      .catch((e: unknown) => setError(message(e)))
      .finally(() => setAsking(false))
  }

  function chooseAgain(id: number) {
    setAsking(true)
    setError('')
    retrySelection(id)
      .then(pipeline.refresh)
      .catch((e: unknown) => setError(message(e)))
      .finally(() => setAsking(false))
  }

  const choices = (
    <div className="select-choices">
      {CHOICES.map((choice) => (
        <div key={choice.mode} className="card select-choice">
          <h3 className="display display-m">{choice.title}</h3>
          <p className="muted">{choice.text}</p>
          <Pill
            variant={choice.mode === 'auto' ? 'soft' : 'primary'}
            disabled={asking || data.blocked !== null}
            onClick={() => start(choice.mode)}
          >
            {choice.title}
          </Pill>
        </div>
      ))}
    </div>
  )

  return (
    <>
      {error && (
        <p className="select-error" role="alert">
          {error}
        </p>
      )}
      {!canEdit && <p className="muted">You have read-only access, so you can look but not choose.</p>}

      {phase === 'picking' && (
        <div className="card step-note">
          <p role="status">
            <span className="spinner" aria-hidden /> {job?.stage ?? 'Waiting to start'}…
          </p>
        </div>
      )}

      {phase === 'rendering' && (
        <div className="card step-note">
          <p role="status">
            <span className="spinner" aria-hidden /> The video is being made: {job?.stage ?? 'waiting to start'}.
          </p>
          <PillLink to={withEvent('/staff/video')} variant="violet" size="sm">
            Watch the progress
          </PillLink>
        </div>
      )}

      {phase === 'failed' && job && (
        <section className="card select-failed" aria-labelledby="failed-title">
          <h2 id="failed-title" className="display display-m">
            It didn't work
          </h2>
          <p role="alert">{job.error ?? 'The video could not be made.'}</p>
          {canEdit && job.can_retry && (
            <div className="select-row">
              <Pill disabled={asking} onClick={() => chooseAgain(job.id)}>
                Choose again
              </Pill>
              <span className="muted">Your choices were kept.</span>
            </div>
          )}
        </section>
      )}

      {phase === 'review' && job && (
        canEdit ? (
          <>
            <AdminReview
              key={job.id}
              renderId={job.id}
              initialMode={job.mode}
              onFinished={() => {
                pipeline.refresh()
                toVideo()
              }}
              onDiscarded={pipeline.refresh}
            />
            <details className="card select-restart">
              <summary>Start a different way</summary>
              <p className="muted">Starting a new one drops the segments you are choosing from.</p>
              {choices}
            </details>
          </>
        ) : (
          <p className="muted" role="status">
            The segments are ready and waiting for someone with edit access to choose.
          </p>
        )
      )}

      {canEdit && (phase === 'idle' || phase === 'failed') && (
        <section aria-labelledby="choices-title" className="select-section">
          <h2 id="choices-title" className="display display-m">
            {phase === 'failed' ? 'Or start again' : 'How do you want to choose?'}
          </h2>
          {data.blocked && (
            <p className="muted" role="status">
              {data.blocked}
            </p>
          )}
          {phase === 'idle' && data.video && (
            <p className="muted">
              There is a video already. Choosing again makes another one.{' '}
              <Link to={withEvent('/staff/video')}>See it</Link>
            </p>
          )}
          {choices}
        </section>
      )}
    </>
  )
}
