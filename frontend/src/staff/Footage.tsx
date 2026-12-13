import { useContext, useState } from 'react'
import { type Clip, type Dashboard, previewUrl } from '../admin/api'
import { PillLink } from '../ui/Pill'
import { SegmentedTabs } from '../ui/SegmentedTabs'
import UploadPage from '../upload/UploadPage'
import { countClips, formatLength, isProcessing, needsLook, preparationText, withEvent } from './pipeline'
import { StaffGate } from './StaffGate'
import { StaffAccessContext } from './staffAccessContext'
import { StaffShell } from './StaffShell'
import { usePipeline } from './usePipeline'

const STATUS: Record<string, { label: string; chip: string }> = {
  uploading: { label: 'Uploading', chip: 'chip-muted' },
  uploaded: { label: 'Waiting to be processed', chip: 'chip-muted' },
  compressing: { label: 'Processing', chip: 'chip-cyan' },
  compressed: { label: 'Ready', chip: '' },
  synced: { label: 'Ready', chip: '' },
  unsynced: { label: 'Ready', chip: '' },
  failed: { label: 'Failed', chip: 'chip-coral' },
}

type Filter = 'all' | 'attention' | 'processing'
const FILTERS: { id: Filter; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'attention', label: 'Needs a look' },
  { id: 'processing', label: 'Processing' },
]

const matches = (clip: Clip, filter: Filter) =>
  filter === 'all' || (filter === 'attention' ? needsLook(clip) : isProcessing(clip))

const EMPTY: Record<Filter, string> = {
  all: 'No clips yet. Add footage here or share the fan upload page.',
  attention: 'Nothing needs a look.',
  processing: 'Nothing is being processed.',
}

export default function Footage() {
  const pipeline = usePipeline()
  const access = useContext(StaffAccessContext)
  const staffAccount = access.kind === 'signed-in' ? access.session.email : undefined
  return (
    <StaffShell
      title="Upload"
      pipeline={pipeline}
      step="upload"
    >
      <StaffGate pipeline={pipeline}>
        {(data) => (
          <div className="footage-workspace">
            <div className="footage-upload">
              <UploadPage key={JSON.stringify([staffAccount, data.event.hashtag])} hashtag={data.event.hashtag}
                embedded staffAccount={staffAccount} onClipSent={pipeline.refresh} />
              <a className="footage-fan-link" href={`/e/${encodeURIComponent(data.event.hashtag)}`}>Open the fan upload page</a>
            </div>
            <div className="footage-library">
              <Onward data={data} />
              <ClipList key={data.event.hashtag} clips={data.clips} />
            </div>
          </div>
        )}
      </StaffGate>
    </StaffShell>
  )
}

/** Choose stays available even while the worker is preparing drafts. */
function Onward({ data }: { data: Dashboard }) {
  const counts = countClips(data.clips)
  const hasDraft = data.drafts.length > 0
  const canWatch = !hasDraft && data.videos.length > 0
  const to = canWatch ? '/staff/video' : '/staff/review'
  const label = hasDraft ? 'Choose shots' : canWatch ? 'Watch the video' : 'Go to Choose'
  const working = !hasDraft && !canWatch && data.worker.running && (counts.processing > 0 ||
    data.sync.state === 'running' || data.preparation.state === 'running')
  const status = hasDraft ? 'A draft is ready to review.'
    : canWatch ? 'Your rendered video is ready.'
      : counts.processing ? 'Clips are processing. You can add more while you wait.'
        : preparationText(data) ?? (counts.total ? data.blocked : null) ?? 'Add clips to start preparing a draft.'
  return (
    <section className="card footage-next" aria-label="Next step">
      <div>
        <h2>Next step</h2>
        <p className="muted footage-next-status" role="status">
          {working && <span className="upload-state-spinner" aria-hidden="true" />}
          <span>{status}</span>
        </p>
      </div>
      <PillLink to={withEvent(to, data.event.hashtag)} variant="violet">
        {label}
      </PillLink>
    </section>
  )
}

function ClipList({ clips }: { clips: Clip[] }) {
  const [filter, setFilter] = useState<Filter>('all')
  const counts = countClips(clips)
  // Filters are only worth showing while some clip is processing or has failed.
  const filtering = counts.processing > 0 || counts.failed > 0
  const shown = filtering ? clips.filter((clip) => matches(clip, filter)) : clips

  return (
    <section aria-labelledby="clips-title" className="footage-clips">
      <h2 id="clips-title" className="display display-m">
        Event footage <span className="muted">({counts.total})</span>
      </h2>
      {filtering && <SegmentedTabs tabs={FILTERS} value={filter} onChange={setFilter} label="Filter clips" idPrefix="footage" />}
      <div id="footage-panel" role={filtering ? 'tabpanel' : undefined} aria-labelledby={filtering ? `footage-tab-${filter}` : undefined}>
        {shown.length === 0 ? (
          <p className="muted footage-empty">{EMPTY[filter]}</p>
        ) : (
          <ul className="footage-grid">
            {shown.map((clip) => (
              <ClipCard key={clip.id} clip={clip} />
            ))}
          </ul>
        )}
      </div>
    </section>
  )
}

function ClipCard({ clip }: { clip: Clip }) {
  const status = STATUS[clip.status] ?? { label: clip.status, chip: 'chip-muted' }
  return (
    <li className="card footage-card">
      {clip.has_preview ? (
        <video
          className="footage-video"
          src={previewUrl(clip.id)}
          controls
          playsInline
          preload="metadata"
          aria-label={`Preview of ${clip.name}`}
        />
      ) : (
        <div className="footage-video footage-novideo">No preview yet</div>
      )}
      <div className="footage-info">
        <strong title={clip.name}>{clip.name}</strong>
        <span className="muted">
          From {clip.from}
          {clip.duration_s !== null && ` · ${formatLength(clip.duration_s)}`}
        </span>
        <span className="footage-chips">
          <span className={`chip ${status.chip || 'chip-muted'}`}>{status.label}</span>
          {clip.used_seconds !== null && (
            <span className="chip chip-violet">In the latest video: {clip.used_seconds.toFixed(1)} s</span>
          )}
        </span>
        {clip.failure_reason && <span className="footage-why">{clip.failure_reason}</span>}
      </div>
    </li>
  )
}
