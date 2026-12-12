import { type CSSProperties, type PointerEvent, useEffect, useRef, useState } from 'react'
import { type Draft, DRAFTS, formatTime, handleOf, type Mood, type TransitionKind } from '../demo/data'
import { ClipArt } from '../ui/ClipArt'
import { Pill } from '../ui/Pill'
import { StaffShell } from './StaffShell'

const SEEDS: Record<string, number> = {}
const seedOf = (clipId: string) => (SEEDS[clipId] ??= Number(clipId.replace(/\D/g, '')) * 3 + 1)

type Decision = { draft: Draft; verdict: 'approved' | 'rejected' }

// How far (px) a card must be dragged to count as a swipe.
const SWIPE = 110

export default function Review() {
  const [queue, setQueue] = useState(DRAFTS)
  const [decisions, setDecisions] = useState<Decision[]>([])
  const [leaving, setLeaving] = useState<'left' | 'right' | null>(null)
  const [rendering, setRendering] = useState(false)
  const top = queue[0]

  const decide = (verdict: Decision['verdict']) => {
    if (!top || leaving || rendering) return
    setLeaving(verdict === 'approved' ? 'right' : 'left')
    window.setTimeout(() => {
      setDecisions((list) => [{ draft: top, verdict }, ...list])
      setQueue((list) => list.slice(1))
      setLeaving(null)
    }, 320)
  }

  const undo = () => {
    const [last, ...rest] = decisions
    if (!last) return
    setDecisions(rest)
    setQueue((list) => [last.draft, ...list])
  }

  // R-4: a change to the draft re-renders it. Here that's simulated with a short wait.
  const adjust = (patch: { mood?: Mood; transition?: TransitionKind }) => {
    if (!top) return
    setRendering(true)
    window.setTimeout(() => {
      setQueue(([first, ...rest]) => [
        {
          ...first,
          version: first.version + 1,
          moment: { ...first.moment, mood: patch.mood ?? first.moment.mood },
          segments: patch.transition
            ? first.segments.map((s, i) => ({
                ...s,
                transition: i === 0 ? s.transition : { kind: patch.transition!, duration: patch.transition === 'cut' ? 0 : 0.25 },
              }))
            : first.segments,
        },
        ...rest,
      ])
      setRendering(false)
    }, 1400)
  }

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLElement && e.target.closest('input, select, textarea')) return
      if (e.key === 'ArrowRight') decide('approved')
      if (e.key === 'ArrowLeft') decide('rejected')
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const approved = decisions.filter((d) => d.verdict === 'approved')

  return (
    <StaffShell
      title="Review"
      intro="Finished drafts, cut from the most-filmed moments. Swipe right to approve, left to reject, or use the buttons or arrow keys. Nothing goes out without a yes."
    >
      <div className="review-layout">
        <section className="review-stack-wrap" aria-label="Drafts to review">
          <div className="review-stack">
            {queue
              .slice(0, 3)
              .reverse()
              .map((draft) => {
                const depth = queue.indexOf(draft)
                return (
                  <SwipeCard
                    key={draft.id}
                    draft={draft}
                    depth={depth}
                    leaving={depth === 0 ? leaving : null}
                    rendering={depth === 0 && rendering}
                    onSwipe={decide}
                  />
                )
              })}
            {!top && (
              <div className="review-done">
                <p className="display display-m">All caught up</p>
                <p className="muted">New drafts appear here as clips come in.</p>
              </div>
            )}
          </div>
          <div className="review-buttons">
            <button type="button" className="review-btn is-reject" aria-label="Reject" onClick={() => decide('rejected')} disabled={!top}>
              ✕
            </button>
            <button type="button" className="review-btn is-undo" aria-label="Undo" onClick={undo} disabled={!decisions.length}>
              ↶
            </button>
            <button type="button" className="review-btn is-approve" aria-label="Approve" onClick={() => decide('approved')} disabled={!top}>
              ✓
            </button>
          </div>
          <p className="muted review-count">
            {queue.length} to review · {approved.length} approved · {decisions.length - approved.length} rejected
          </p>
        </section>

        {top && <Inspector draft={top} rendering={rendering} onAdjust={adjust} />}
      </div>

      {approved.length > 0 && (
        <section className="review-approved" aria-labelledby="approved-title">
          <h2 id="approved-title" className="display display-l">
            Approved
          </h2>
          <div className="review-approved-list">
            {approved.map(({ draft }) => (
              <Approved key={draft.id} draft={draft} />
            ))}
          </div>
        </section>
      )}
    </StaffShell>
  )
}

/** A draft card. The top one can be dragged; the ones under it peek out. */
function SwipeCard({
  draft,
  depth,
  leaving,
  rendering,
  onSwipe,
}: {
  draft: Draft
  depth: number
  leaving: 'left' | 'right' | null
  rendering: boolean
  onSwipe: (verdict: 'approved' | 'rejected') => void
}) {
  const [dx, setDx] = useState(0)
  const [dragging, setDragging] = useState(false)
  const start = useRef<number | null>(null)
  const isTop = depth === 0

  const down = (e: PointerEvent<HTMLDivElement>) => {
    if (!isTop || leaving) return
    start.current = e.clientX
    setDragging(true)
    e.currentTarget.setPointerCapture(e.pointerId)
  }
  const move = (e: PointerEvent) => {
    if (start.current !== null) setDx(e.clientX - start.current)
  }
  const up = () => {
    if (start.current === null) return
    start.current = null
    setDragging(false)
    if (Math.abs(dx) > SWIPE) onSwipe(dx > 0 ? 'approved' : 'rejected')
    setDx(0)
  }

  const x = leaving ? (leaving === 'right' ? 700 : -700) : dx
  const style = {
    '--depth': depth,
    transform: isTop ? `translateX(${x}px) rotate(${x / 18}deg)` : undefined,
    transition: dragging ? 'none' : undefined,
    opacity: leaving ? 0 : undefined,
  } as CSSProperties
  const hint = Math.max(-1, Math.min(1, x / SWIPE))

  return (
    <div
      className={`review-card ${isTop ? 'is-top' : ''}`}
      style={style}
      onPointerDown={down}
      onPointerMove={move}
      onPointerUp={up}
      onPointerCancel={up}
      aria-hidden={!isTop}
    >
      {isTop ? <Player draft={draft} key={`${draft.id}-${draft.version}`} /> : <ClipArt seed={draft.seed} live={false} className="review-player" />}
      <span className="review-stamp is-yes" style={{ opacity: Math.max(0, hint) }}>
        Approve
      </span>
      <span className="review-stamp is-no" style={{ opacity: Math.max(0, -hint) }}>
        Reject
      </span>
      <div className="review-card-info">
        <div className="review-card-chips">
          <span className="chip chip-violet">{draft.moment.mood}</span>
          <span className="chip chip-outline">v{draft.version}</span>
          <span className="chip chip-outline">{Math.round(draft.moment.end - draft.moment.start)} s</span>
        </div>
        <p className="display review-card-song">{draft.moment.song}</p>
        <p className="muted">{draft.moment.reasons.join(' · ')}</p>
      </div>
      {rendering && (
        <div className="review-rendering">
          <span className="spinner" aria-hidden />
          Re-rendering…
        </div>
      )}
    </div>
  )
}

/** Plays the draft's segments in turn, each for its real length, with its transition. */
function Player({ draft }: { draft: Draft }) {
  const [index, setIndex] = useState(0)
  const segment = draft.segments[index]

  useEffect(() => {
    const ms = (segment.end - segment.start) * 1000
    const timer = window.setTimeout(() => setIndex((i) => (i + 1) % draft.segments.length), ms)
    return () => window.clearTimeout(timer)
  }, [segment, draft.segments.length])

  const total = draft.moment.end - draft.moment.start
  return (
    <div className="review-player">
      <ClipArt key={index} seed={seedOf(segment.clip_id)} className={`review-shot is-${segment.transition.kind}`} />
      <div className="review-progress" aria-hidden>
        {draft.segments.map((s, i) => (
          <span
            key={i}
            style={{ flexGrow: s.end - s.start, '--dur': `${s.end - s.start}s` } as CSSProperties}
            className={i < index ? 'is-past' : i === index ? 'is-now' : ''}
          />
        ))}
      </div>
      <span className="chip review-credit">{handleOf(segment.contributor)}</span>
      <span className="review-time">
        {formatTime(segment.start - draft.moment.start)} / {formatTime(total)}
      </span>
    </div>
  )
}

const TRANSITIONS: TransitionKind[] = ['cut', 'crossfade', 'flash', 'zoom', 'whip']

/** R-3 and R-4: what the draft is made of, and changes that re-render it. */
function Inspector({ draft, rendering, onAdjust }: { draft: Draft; rendering: boolean; onAdjust: (p: { mood?: Mood; transition?: TransitionKind }) => void }) {
  const style = draft.segments[1]?.transition.kind ?? 'cut'
  return (
    <section className="card review-inspector" aria-label="Draft details">
      <h2 className="display display-m">What's in it</h2>
      <p className="muted">
        {formatTime(draft.moment.start)} to {formatTime(draft.moment.end)} in the set · score {Math.round(draft.moment.score * 100)}
      </p>

      <ol className="review-segments">
        {draft.segments.map((s, i) => (
          <li key={i}>
            <ClipArt seed={seedOf(s.clip_id)} live={false} className="review-seg-thumb" />
            <div>
              <strong>{handleOf(s.contributor)}</strong>
              <span className="muted">
                {(s.end - s.start).toFixed(1)} s · {i === 0 ? 'opens' : s.transition.kind}
              </span>
              <span className="review-reasons">
                {s.reasons.map((r) => (
                  <span key={r} className="chip chip-muted">
                    {r}
                  </span>
                ))}
              </span>
            </div>
          </li>
        ))}
      </ol>

      <div className="review-adjust">
        <label>
          <span>Mood</span>
          <select value={draft.moment.mood} disabled={rendering} onChange={(e) => onAdjust({ mood: e.target.value as Mood })}>
            <option value="energetic">Energetic</option>
            <option value="calm">Calm</option>
          </select>
        </label>
        <label>
          <span>Transitions</span>
          <select value={style} disabled={rendering} onChange={(e) => onAdjust({ transition: e.target.value as TransitionKind })}>
            {TRANSITIONS.map((t) => (
              <option key={t} value={t}>
                {t[0].toUpperCase() + t.slice(1)}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="review-caption">
        <span className="eyebrow">Caption</span>
        <p>{draft.caption}</p>
      </div>
    </section>
  )
}

function Approved({ draft }: { draft: Draft }) {
  const [copied, setCopied] = useState(false)
  const copy = () => {
    navigator.clipboard
      ?.writeText(draft.caption)
      .then(() => {
        setCopied(true)
        window.setTimeout(() => setCopied(false), 1600)
      })
      .catch(() => {})
  }
  return (
    <article className="card review-approved-card">
      <ClipArt seed={draft.seed} className="review-approved-art" />
      <div className="review-approved-copy">
        <p className="display display-m">{draft.moment.song}</p>
        <p className="muted">{draft.caption}</p>
        <div className="review-approved-actions">
          <Pill size="sm" onClick={copy}>
            {copied ? 'Copied' : 'Copy caption'}
          </Pill>
          <Pill size="sm" variant="ghost" disabled title="Rendering isn't built yet">
            Download MP4
          </Pill>
        </div>
      </div>
    </article>
  )
}
