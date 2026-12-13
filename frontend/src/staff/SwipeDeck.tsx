import { type CSSProperties, type PointerEvent, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { previewUrl, type Segment, type Slot } from '../admin/api'
import { swipeQueue, useReview } from '../admin/useReview'
import { Pill } from '../ui/Pill'
import './swipeDeck.css'

// How far (px) a card must be dragged to count as a swipe.
const SWIPE = 110

type Verdict = 'keep' | 'reject'
type Card = ReturnType<typeof swipeQueue>[number]

/**
 * A draft's shots as a stack of cards: swipe right to use one, left to drop it.
 * Beside it, what the video is made of so far and the button that renders it.
 */
export function SwipeDeck({
  renderId,
  onRendered,
  onDiscarded,
}: {
  renderId: number
  onRendered: () => void
  onDiscarded: () => void
}) {
  const { data, slots, summary, error, busy, decide, undo, undoable, restyle, finish, discard } = useReview(renderId)
  const queue = useMemo(() => swipeQueue(slots), [slots])
  const [leaving, setLeaving] = useState<Verdict | null>(null)
  const timer = useRef<number | undefined>(undefined)
  useEffect(() => () => window.clearTimeout(timer.current), [])
  const top = queue[0]

  const swipe = useCallback(
    (verdict: Verdict) => {
      // The last option of a slot can't be rejected: the video needs one.
      if (!top || leaving || (verdict === 'reject' && top.last)) return
      setLeaving(verdict)
      timer.current = window.setTimeout(() => {
        decide({ [top.segment.id]: verdict })
        setLeaving(null)
      }, 320)
    },
    [top, leaving, decide],
  )

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return
      if (e.target instanceof HTMLElement && e.target.closest('input, select, textarea')) return
      if (e.key === 'ArrowRight') swipe('keep')
      else if (e.key === 'ArrowLeft') swipe('reject')
      else return
      e.preventDefault()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [swipe])

  if (!data) {
    return (
      <p className="muted" role={error ? 'alert' : 'status'}>
        {error || 'Loading the shots…'}
      </p>
    )
  }

  return (
    <div className="deck-layout">
      <section className="deck-stack-wrap" aria-label="Shots to choose from">
        <div className="deck-stack">
          {queue
            .slice(0, 3)
            .reverse()
            .map((card) => {
              const depth = queue.indexOf(card)
              return (
                <SwipeCard
                  key={card.segment.id}
                  card={card}
                  depth={depth}
                  leaving={depth === 0 ? leaving : null}
                  onSwipe={swipe}
                />
              )
            })}
          {!top && (
            <div className="deck-done">
              <p className="display display-m">All caught up</p>
              <p className="muted">
                {summary.kept >= data.needed ? 'Every slot has a shot.' : 'Open slots get the best shot left.'}
              </p>
              <Pill size="lg" variant="violet" onClick={() => finish(onRendered)} disabled={busy || summary.empty.length > 0}>
                Render video
              </Pill>
            </div>
          )}
        </div>
        <div className="deck-buttons">
          <button type="button" className="deck-btn is-reject" aria-label="Reject" onClick={() => swipe('reject')} disabled={!top || top.last}>
            ✕
          </button>
          <button type="button" className="deck-btn is-undo" aria-label="Undo" onClick={() => !leaving && undo()} disabled={!undoable}>
            ↶
          </button>
          <button type="button" className="deck-btn is-approve" aria-label="Approve" onClick={() => swipe('keep')} disabled={!top}>
            ✓
          </button>
        </div>
      </section>

      <section className="card deck-inspector" aria-label="Draft details">
        <h2 className="display display-m">What's in it</h2>
        <ol className="deck-segments">
          {slots.map((slot) => (
            <SlotRow
              key={slot.slot}
              slot={slot}
              // Puts the slot's shots back in the deck, so an earlier choice can be changed.
              onReopen={() => decide(Object.fromEntries(slot.candidates.filter((c) => c.decision).map((c) => [c.id, null])))}
            />
          ))}
        </ol>

        <details className="deck-style">
          <summary>Template and title</summary>
          <div className="deck-adjust">
          <label>
            <span>Template</span>
            <select value={data.style.template} onChange={(e) => restyle({ template: e.target.value })}>
              {data.templates.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                  {t.id === data.suggestion.template && ' (suggested)'}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>Title on the video</span>
            <input
              type="text"
              maxLength={60}
              defaultValue={data.style.title ?? ''}
              placeholder="Up to the template"
              onBlur={(e) => {
                const title = e.target.value.trim() || null
                if (title !== data.style.title) restyle({ title })
              }}
            />
          </label>
          </div>
        </details>

        {error && (
          <p className="deck-alert" role="alert">
            {error}
          </p>
        )}
        {summary.empty.length > 0 && (
          <p className="deck-alert" role="alert">
            Every shot of slot {summary.empty.join(', ')} was rejected. Undo one to render.
          </p>
        )}
        <div className="deck-actions">
          <Pill onClick={() => finish(onRendered)} disabled={busy || summary.empty.length > 0}>
            Render
          </Pill>
          <button type="button" className="text-button" onClick={() => discard(onDiscarded)} disabled={busy}>
            Discard draft
          </button>
        </div>
      </section>
    </div>
  )
}

/** The part of a clip a shot uses, repeating while `playing`. */
function ShotVideo({
  segment,
  playing = false,
  muted = true,
  className,
  onProgress,
}: {
  segment: Segment
  playing?: boolean
  muted?: boolean
  className: string
  onProgress?: (at: number) => void
}) {
  const ref = useRef<HTMLVideoElement>(null)
  const { clip_start: start, clip_end: end } = segment

  useEffect(() => {
    const video = ref.current
    if (!video) return
    if (playing) void video.play().catch(() => undefined)
    else video.pause()
  }, [playing])

  const loop = (video: HTMLVideoElement) => {
    if (video.currentTime >= end - 0.05 || video.currentTime < start - 0.5) {
      video.currentTime = start
      if (playing) void video.play().catch(() => undefined)
    }
    onProgress?.(Math.max(0, video.currentTime - start))
  }

  return (
    <video
      ref={ref}
      className={className}
      // The #t fragment lets the browser fetch only that part of the copy.
      src={`${previewUrl(segment.clip_id)}#t=${start.toFixed(2)},${end.toFixed(2)}`}
      muted={muted}
      playsInline
      preload="metadata"
      onTimeUpdate={(e) => loop(e.currentTarget)}
      onEnded={(e) => loop(e.currentTarget)}
    />
  )
}

/** A shot card. The top one plays and can be dragged; the ones under it peek out. */
function SwipeCard({
  card,
  depth,
  leaving,
  onSwipe,
}: {
  card: Card
  depth: number
  leaving: Verdict | null
  onSwipe: (verdict: Verdict) => void
}) {
  const { segment, slot, last } = card
  const [dx, setDx] = useState(0)
  const [dragging, setDragging] = useState(false)
  const [muted, setMuted] = useState(true)
  const [at, setAt] = useState(0)
  const start = useRef<number | null>(null)
  const isTop = depth === 0
  const length = segment.clip_end - segment.clip_start

  const down = (e: PointerEvent<HTMLDivElement>) => {
    if (!isTop || leaving) return
    start.current = e.clientX
    setDragging(true)
    e.currentTarget.setPointerCapture(e.pointerId)
  }
  const move = (e: PointerEvent) => {
    if (start.current !== null) setDx(e.clientX - start.current)
  }
  const release = () => {
    start.current = null
    setDragging(false)
    setDx(0)
  }
  const up = (e: PointerEvent) => {
    if (start.current === null) return
    // Measured here: a quick flick can end before the last move has been drawn.
    const travelled = e.clientX - start.current
    release()
    if (Math.abs(travelled) > SWIPE) onSwipe(travelled > 0 ? 'keep' : 'reject')
  }

  const x = leaving ? (leaving === 'keep' ? 700 : -700) : dx
  const style = {
    '--depth': depth,
    transform: isTop ? `translateX(${x}px) rotate(${x / 18}deg)` : undefined,
    transition: dragging ? 'none' : undefined,
    opacity: leaving ? 0 : undefined,
  } as CSSProperties
  const hint = Math.max(-1, Math.min(1, x / SWIPE))

  return (
    <div
      className={`deck-card ${isTop ? 'is-top' : ''}`}
      style={style}
      onPointerDown={down}
      onPointerMove={move}
      onPointerUp={up}
      onPointerCancel={release}
      aria-hidden={!isTop}
    >
      <ShotVideo segment={segment} playing={isTop} muted={!isTop || muted} className="deck-player" onProgress={setAt} />
      {isTop && (
        <>
          <div className="deck-progress" aria-hidden>
            <span style={{ width: `${Math.min(100, (at / length) * 100)}%` }} />
          </div>
          <button
            type="button"
            className="chip deck-sound"
            aria-pressed={!muted}
            onPointerDown={(e) => e.stopPropagation()}
            onClick={() => setMuted((m) => !m)}
          >
            {muted ? 'Sound off' : 'Sound on'}
          </button>
        </>
      )}
      <span className="deck-stamp is-yes" style={{ opacity: Math.max(0, hint) }}>
        Approve
      </span>
      <span className="deck-stamp is-no" style={{ opacity: Math.max(0, -hint) }}>
        Reject
      </span>
      <div className="deck-card-info">
        <div className="deck-card-chips">
          <span className="chip chip-violet">Slot {slot.slot + 1}</span>
          {segment.suggested && <span className="chip chip-outline">Suggested</span>}
        </div>
        <p className="display deck-card-song">{segment.from}</p>
        <p className="muted">
          {last ? "The slot's only option left, so it stays." : segment.reasons.join(' · ')}
        </p>
      </div>
    </div>
  )
}

/** One slot of the video: the shot chosen for it, or the one that would be used. */
function SlotRow({ slot, onReopen }: { slot: Slot; onReopen: () => void }) {
  const kept = slot.candidates.find((c) => c.decision === 'keep')
  const open = slot.candidates.filter((c) => c.decision !== 'reject')
  const shot = kept ?? open.find((c) => c.suggested) ?? open[0]
  return (
    <li className={kept ? 'is-kept' : ''}>
      {shot ? <ShotVideo segment={shot} className="deck-seg-thumb" /> : <div className="deck-seg-thumb" />}
      <div>
        <strong>{shot ? shot.from : 'No shot left'}</strong>
        <span className="muted">
          Slot {slot.slot + 1}
          {kept && ' · chosen'}
        </span>
        {slot.candidates.some((c) => c.decision) && (
          <button type="button" className="text-button" aria-label={`Change slot ${slot.slot + 1}`} onClick={onReopen}>
            Change
          </button>
        )}
      </div>
    </li>
  )
}
