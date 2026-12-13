import { useContext, useState } from 'react'
import { cancelReview, type Dashboard, finishSelection, retrySelection } from '../admin/api'
import { navigate } from '../ui/navigation'
import { Pill, PillLink } from '../ui/Pill'
import { SegmentedTabs } from '../ui/SegmentedTabs'
import { activeJobs, describeDraft, failedJobs, preparationText, withEvent } from './pipeline'
import { StaffGate } from './StaffGate'
import { StaffShell } from './StaffShell'
import { SwipeDeck } from './SwipeDeck'
import { canEditPipeline, StaffAccessContext } from './staffAccessContext'
import { usePipeline, type Pipeline } from './usePipeline'

type Mode = 'swipe' | 'auto'
const MODES: { id: Mode; label: string }[] = [
  { id: 'swipe', label: 'Swipe' },
  { id: 'auto', label: 'Automatic' },
]

const message = (e: unknown) => (e instanceof Error ? e.message : 'Something went wrong.')

/** The Select step: the drafts, each to change and render. */
export default function Select() {
  const pipeline = usePipeline()
  const canEdit = canEditPipeline(useContext(StaffAccessContext))
  return (
    <StaffShell
      title="Choose"
      pipeline={pipeline}
      step="select"
      compact
    >
      <StaffGate pipeline={pipeline}>{(data) => <SelectBody data={data} canEdit={canEdit} pipeline={pipeline} />}</StaffGate>
    </StaffShell>
  )
}

/** The draft the address names, for example after a video was reopened. */
const draftFromUrl = () => Number(new URLSearchParams(window.location.search).get('draft')) || null

function SelectBody({ data, canEdit, pipeline }: { data: Dashboard; canEdit: boolean; pipeline: Pipeline }) {
  const [asking, setAsking] = useState(false)
  const [error, setError] = useState('')
  const [picked, setPicked] = useState(draftFromUrl)
  const [view, setView] = useState<Mode>('swipe')
  const { drafts } = data
  // The deck is the screen: it opens on the first draft without a click.
  const current = drafts.find((draft) => draft.id === picked) ?? drafts[0]
  const done = () => {
    setPicked(null)
    pipeline.refresh()
  }
  const watch = () => navigate(withEvent('/staff/video'))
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
                <Pill disabled={asking} onClick={() => ask(retrySelection(job.id).then(() => setPicked(job.id)))}>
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

      {drafts.length === 0 && !status && (
        <div className="select-auto card">
          <p role="status">{data.blocked ?? 'There are no drafts now. New footage brings new ones.'}</p>
          <PillLink to={withEvent('/staff/footage')} variant="violet">
            Add footage
          </PillLink>
        </div>
      )}

      {current && (
        <div className="select-toolbar">
          {drafts.length > 1 && (
            <SegmentedTabs
              // What tells the drafts apart is there on hover.
              tabs={drafts.map((draft, i) => ({ id: String(draft.id), label: `Draft ${i + 1}`, title: describeDraft(draft) }))}
              value={String(current.id)}
              onChange={(id) => setPicked(Number(id))}
              label="Drafts"
              idPrefix="draft"
            />
          )}
          {canEdit && <SegmentedTabs tabs={MODES} value={view} onChange={setView} label="How to choose the shots" idPrefix="choose" />}
        </div>
      )}

      {canEdit && current && (
        <div id="draft-panel">
          <div id="choose-panel" role="tabpanel" aria-labelledby={`choose-tab-${view}`}>
            {view === 'swipe' && <SwipeDeck key={current.id} renderId={current.id} onRendered={watch} onDiscarded={done} />}
            {view === 'auto' && (
              <section className="card select-auto" aria-label="Automatic">
                <p>Every camera is picked for you. Shots you already chose or rejected stay that way.</p>
                <Pill disabled={asking} onClick={() => ask(finishSelection(current.id).then(watch))}>
                  Render
                </Pill>
              </section>
            )}
          </div>
        </div>
      )}
    </>
  )
}
