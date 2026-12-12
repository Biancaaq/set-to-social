import { type CSSProperties, useState } from 'react'
import { type Clip, type ClipStatus, CLIPS, CONTRIBUTORS, EVENT, formatTime, handleOf, songAt } from '../demo/data'
import { ClipArt } from '../ui/ClipArt'
import { Pill } from '../ui/Pill'
import { SegmentedTabs } from '../ui/SegmentedTabs'
import { StaffShell } from './StaffShell'

const STATUS: Record<ClipStatus, { label: string; chip: string }> = {
  uploading: { label: 'Uploading', chip: 'chip-muted' },
  compressing: { label: 'Compressing', chip: 'chip-muted' },
  analyzing: { label: 'Analyzing', chip: 'chip-cyan' },
  synced: { label: 'Synced', chip: 'chip-yellow' },
  ready: { label: 'Ready', chip: '' },
  unsynced: { label: 'Not synced', chip: 'chip-coral' },
  flagged: { label: 'Flagged', chip: 'chip-pink' },
  failed: { label: 'Failed', chip: 'chip-coral' },
  withdrawn: { label: 'Withdrawn', chip: 'chip-muted' },
}

type Filter = 'all' | 'attention' | 'synced' | 'processing'
const FILTERS: { id: Filter; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'attention', label: 'Needs a look' },
  { id: 'synced', label: 'On the timeline' },
  { id: 'processing', label: 'Processing' },
]

const matches = (clip: Clip, filter: Filter) =>
  filter === 'all' ||
  (filter === 'attention' && ['unsynced', 'flagged', 'failed'].includes(clip.status)) ||
  (filter === 'synced' && clip.offset !== null && clip.status !== 'flagged') ||
  (filter === 'processing' && ['uploading', 'compressing', 'analyzing'].includes(clip.status))

export default function Footage() {
  const [clips, setClips] = useState(CLIPS)
  const [filter, setFilter] = useState<Filter>('all')
  const [selected, setSelected] = useState<string | null>(null)
  const shown = clips.filter((c) => matches(c, filter))
  const clip = clips.find((c) => c.id === selected) ?? null

  const change = (id: string, patch: Partial<Clip>) =>
    setClips((list) => list.map((c) => (c.id === id ? { ...c, ...patch } : c)))

  const counts = {
    phones: new Set(clips.map((c) => c.contributor)).size,
    synced: clips.filter((c) => c.offset !== null).length,
    attention: clips.filter((c) => matches(c, 'attention')).length,
  }

  return (
    <StaffShell
      title="Footage"
      intro="Every clip from fans and staff on one timeline, matched to the soundboard. Clips the sync isn't sure about wait here for you instead of being guessed."
    >
      <div className="footage-stats">
        <Stat n={clips.length} label="clips" color="var(--text)" />
        <Stat n={counts.phones} label="phones" color="var(--cyan)" />
        <Stat n={counts.synced} label="on the timeline" color="var(--yellow)" />
        <Stat n={counts.attention} label="need a look" color="var(--coral)" />
      </div>

      <SegmentedTabs tabs={FILTERS} value={filter} onChange={setFilter} label="Filter clips" idPrefix="footage" />

      <div id="footage-panel" role="tabpanel" aria-labelledby={`footage-tab-${filter}`} className="footage-layout">
        <div className="footage-main">
          <Timeline clips={shown} selected={selected} onSelect={setSelected} />

          <ul className="footage-list">
            {shown.map((c) => (
              <li key={c.id}>
                <button
                  type="button"
                  className="footage-row"
                  aria-pressed={c.id === selected}
                  onClick={() => setSelected(c.id === selected ? null : c.id)}
                >
                  <ClipArt seed={c.seed} live={false} className="footage-thumb" />
                  <span className="footage-row-main">
                    <strong>{c.name}</strong>
                    <span className="muted">
                      {handleOf(c.contributor)} · {formatTime(c.duration)}
                      {c.offset !== null && ` · at ${formatTime(c.offset)}, ${songAt(c.offset)}`}
                    </span>
                  </span>
                  <span className={`chip ${STATUS[c.status].chip}`}>{STATUS[c.status].label}</span>
                </button>
              </li>
            ))}
            {!shown.length && <li className="muted footage-empty">Nothing here. Everything's on the timeline.</li>}
          </ul>
        </div>

        <aside className={`card footage-detail ${clip ? 'is-open' : ''}`} aria-label="Selected clip">
          {clip ? <Detail clip={clip} onChange={(patch) => change(clip.id, patch)} onClose={() => setSelected(null)} /> : <p className="muted">Pick a clip to see its details.</p>}
        </aside>
      </div>
    </StaffShell>
  )
}

function Stat({ n, label, color }: { n: number; label: string; color: string }) {
  return (
    <div className="footage-stat" style={{ color }}>
      <span className="display">{n}</span>
      <span>{label}</span>
    </div>
  )
}

/** One lane per phone; each synced clip is a bar at its place in the set. */
function Timeline({ clips, selected, onSelect }: { clips: Clip[]; selected: string | null; onSelect: (id: string) => void }) {
  const placed = clips.filter((c) => c.offset !== null)
  const lanes = CONTRIBUTORS.filter((p) => placed.some((c) => c.contributor === p.id))
  const pct = (s: number) => `${(s / EVENT.duration) * 100}%`

  return (
    <div className="card timeline">
      <div className="timeline-songs">
        {EVENT.setlist.map((item, i) => {
          const end = EVENT.setlist[i + 1]?.start ?? EVENT.duration
          return (
            <span key={item.song} style={{ left: pct(item.start), width: pct(end - item.start) }}>
              {item.song}
            </span>
          )
        })}
      </div>
      <div className="timeline-lanes">
        {lanes.map((person) => (
          <div key={person.id} className="timeline-lane">
            <span className="timeline-who">
              {person.handle ?? 'A fan'}
              {person.role === 'staff' && <em> staff</em>}
            </span>
            <div className="timeline-track">
              {placed
                .filter((c) => c.contributor === person.id)
                .map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    className={`timeline-clip is-${c.status}`}
                    aria-pressed={c.id === selected}
                    aria-label={`${c.name}, ${formatTime(c.offset!)} to ${formatTime(c.offset! + c.duration)}`}
                    style={{ left: pct(c.offset!), width: `max(6px, ${pct(c.duration)})` } as CSSProperties}
                    onClick={() => onSelect(c.id)}
                  />
                ))}
            </div>
          </div>
        ))}
        {!lanes.length && <p className="muted">No clips from this filter are on the timeline.</p>}
      </div>
      <div className="timeline-ruler">
        {[0, 5, 10, 15, 20, 25, 30].map((m) => (
          <span key={m} style={{ left: pct(m * 60) }}>
            {m}:00
          </span>
        ))}
      </div>
    </div>
  )
}

function Detail({ clip, onChange, onClose }: { clip: Clip; onChange: (patch: Partial<Clip>) => void; onClose: () => void }) {
  return (
    <div className="footage-detail-body" key={clip.id}>
      <div className="footage-detail-head">
        <span className={`chip ${STATUS[clip.status].chip}`}>{STATUS[clip.status].label}</span>
        <button type="button" className="round footage-close" aria-label="Close" onClick={onClose}>
          ×
        </button>
      </div>
      <ClipArt seed={clip.seed} className="footage-detail-art" />
      <h2 className="footage-detail-title">{clip.name}</h2>
      <dl>
        <dt>From</dt>
        <dd>{handleOf(clip.contributor)}</dd>
        <dt>Length</dt>
        <dd>{formatTime(clip.duration)}</dd>
        <dt>Timeline</dt>
        <dd>{clip.offset !== null ? `${formatTime(clip.offset)}, ${songAt(clip.offset)}` : 'Not placed'}</dd>
        <dt>Sync confidence</dt>
        <dd>
          {clip.confidence !== null ? (
            <span className="confidence" style={{ '--v': clip.confidence } as CSSProperties}>
              {Math.round(clip.confidence * 100)}%
            </span>
          ) : (
            '—'
          )}
        </dd>
      </dl>

      {clip.status === 'failed' && <p className="footage-why">{clip.failure}</p>}
      {clip.status === 'unsynced' && (
        <>
          <p className="footage-why">
            The audio match is too weak to place this clip ({Math.round((clip.confidence ?? 0) * 100)}%, needs 60%).
            Maybe it was filmed far from the speakers.
          </p>
          <Pill variant="violet" onClick={() => onChange({ status: 'synced', offset: 1290, confidence: 1 })}>
            Place it by hand
          </Pill>
        </>
      )}
      {clip.status === 'flagged' && (
        <>
          <p className="footage-why">Held by the content check until someone looks at it.</p>
          <div className="footage-actions">
            <Pill onClick={() => onChange({ status: 'ready' })}>It's fine, use it</Pill>
            <Pill variant="ghost" onClick={() => onChange({ status: 'withdrawn', offset: null })}>
              Remove
            </Pill>
          </div>
        </>
      )}
    </div>
  )
}
