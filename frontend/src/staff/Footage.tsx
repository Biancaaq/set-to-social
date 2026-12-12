import { useState } from 'react'
import { type Clip, previewUrl } from '../admin/api'
import { SegmentedTabs } from '../ui/SegmentedTabs'
import { UploadQueue } from '../upload/UploadQueue'
import { useEventInfo } from '../upload/useEventInfo'
import { countClips, formatLength, formatMB, isProcessing, needsLook } from './pipeline'
import { StaffGate } from './StaffGate'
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
  all: 'No clips yet. Add some above, or share the fan page.',
  attention: 'Nothing needs a look.',
  processing: 'Nothing is being processed.',
}

export default function Footage() {
  const pipeline = usePipeline()
  const { event, loadError } = useEventInfo(pipeline.hashtag)
  return (
    <StaffShell
      title="Upload"
      intro="Add clips here, or share the fan page. Each clip is made smaller on the server, then synced with the others on its own."
      pipeline={pipeline}
      step="upload"
    >
      <StaffGate pipeline={pipeline}>
        {(data) => (
          <>
            <div className="footage-upload">
              {loadError && <p role="alert">{loadError}</p>}
              {event ? (
                <UploadQueue event={event} onClipSent={pipeline.refresh} />
              ) : (
                !loadError && <p className="muted" role="status">Loading the upload box…</p>
              )}
              <p className="muted">
                Fans upload at <a href={`/e/${encodeURIComponent(data.event.hashtag)}`}>/e/{data.event.hashtag}</a>.
              </p>
            </div>
            <ClipList clips={data.clips} />
          </>
        )}
      </StaffGate>
    </StaffShell>
  )
}

function ClipList({ clips }: { clips: Clip[] }) {
  const [filter, setFilter] = useState<Filter>('all')
  const counts = countClips(clips)
  const shown = clips.filter((clip) => matches(clip, filter))

  return (
    <section aria-labelledby="clips-title" className="footage-clips">
      <h2 id="clips-title" className="display display-m">
        Clips <span className="muted">({counts.total})</span>
      </h2>
      <SegmentedTabs tabs={FILTERS} value={filter} onChange={setFilter} label="Filter clips" idPrefix="footage" />
      <div id="footage-panel" role="tabpanel" aria-labelledby={`footage-tab-${filter}`}>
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
          {clip.duration_s !== null && ` · ${formatLength(clip.duration_s)}`} · {formatMB(clip.size)}
        </span>
        <span className="muted">{new Date(clip.created_at).toLocaleString()}</span>
        <span className="footage-chips">
          <span className={`chip ${status.chip}`}>{status.label}</span>
          {clip.used_seconds !== null && (
            <span className="chip chip-violet">In the video: {clip.used_seconds.toFixed(1)} s</span>
          )}
        </span>
        {clip.failure_reason && <span className="footage-why">{clip.failure_reason}</span>}
      </div>
    </li>
  )
}
