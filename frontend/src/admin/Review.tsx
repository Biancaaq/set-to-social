import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { PointerEvent as ReactPointerEvent } from 'react'
import * as api from './api'
import type { Decision, Review as ReviewData, Segment, Slot, Style } from './api'
import './Review.css'

const message = (e: unknown) => (e instanceof Error ? e.message : 'Something went wrong.')

/** Dragging a card further than this (px) decides it. */
const SWIPE_DISTANCE = 110
/** How long a card takes to fly off, in ms. */
const FLY_MS = 180

type Change = Record<number, Decision>

/** The slots with one decision applied, as the server would store them. */
function apply(slots: Slot[], changes: Change): Slot[] {
  return slots.map((slot) => ({
    ...slot,
    candidates: slot.candidates.map((c) => (c.id in changes ? { ...c, decision: changes[c.id] } : c)),
  }))
}

/** What the video would be made of if staff finished now (the server's rules, see edit.resolve). */
function summarize(slots: Slot[]) {
  let kept = 0
  const automatic: number[] = []
  const empty: number[] = []
  for (const slot of slots) {
    if (slot.candidates.some((c) => c.decision === 'keep')) kept++
    else if (slot.candidates.some((c) => c.decision !== 'reject')) automatic.push(slot.slot + 1)
    else empty.push(slot.slot + 1)
  }
  return { kept, automatic, empty }
}

const list = (numbers: number[]) => numbers.join(', ')

/** manual: every slot in a list. mix: swipe through the segments one by one. */
export type View = 'manual' | 'mix'

export default function Review({
  renderId,
  initialView,
  onFinished,
  onDiscarded = onFinished,
}: {
  renderId: number
  initialView: View
  /** Called after the video was queued. */
  onFinished: () => void
  /** Called after the choice was dropped without making a video. Defaults to onFinished. */
  onDiscarded?: () => void
}) {
  const [data, setData] = useState<ReviewData | null>(null)
  const [slots, setSlots] = useState<Slot[]>([])
  // The same slots for code that runs between renders (decisions in quick succession).
  const current = useRef<Slot[]>([])
  const show = useCallback((next: Slot[]) => {
    current.current = next
    setSlots(next)
  }, [])
  const [mode, setMode] = useState<View>(initialView)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  // Saves go one after the other, so the server sees decisions in the order they were made.
  const saving = useRef<Promise<unknown>>(Promise.resolve())
  const undoStack = useRef<Change[]>([])
  const [undoable, setUndoable] = useState(false)

  const load = useCallback(() => {
    api
      .getReview(renderId)
      .then((review) => {
        setData(review)
        show(review.slots)
        setError('')
      })
      .catch((e: unknown) => setError(message(e)))
  }, [renderId, show])

  useEffect(load, [load])

  /** Shows the decisions at once and saves them; if saving fails the server's state returns. */
  const decide = useCallback(
    (changes: Change, remember = true) => {
      if (remember) {
        const before: Change = {}
        for (const slot of current.current)
          for (const c of slot.candidates) if (c.id in changes) before[c.id] = c.decision
        undoStack.current.push(before)
      }
      show(apply(current.current, changes))
      setUndoable(undoStack.current.length > 0)
      saving.current = saving.current
        .then(() => api.saveSelection(renderId, changes))
        .then(() => setError(''))
        .catch((e: unknown) => {
          setError(`${message(e)} The saved choice is shown again.`)
          undoStack.current = []
          setUndoable(false)
          load()
        })
    },
    [renderId, load, show],
  )

  /** Shows a new look at once and saves it, after the decisions made before it. */
  function restyle(changes: Partial<Style>) {
    if (!data) return
    const style = { ...data.style, ...changes }
    setData({ ...data, style })
    saving.current = saving.current
      .then(() => api.saveStyle(renderId, style))
      .then(() => setError(''))
      .catch((e: unknown) => {
        setError(`${message(e)} The saved template is shown again.`)
        load()
      })
  }

  const undo = useCallback(() => {
    const previous = undoStack.current.pop()
    if (previous) decide(previous, false)
    setUndoable(undoStack.current.length > 0)
  }, [decide])

  const summary = useMemo(() => summarize(slots), [slots])

  function finish() {
    setBusy(true)
    saving.current
      .then(() => api.finishSelection(renderId))
      .then(onFinished)
      .catch((e: unknown) => setError(message(e)))
      .finally(() => setBusy(false))
  }

  function discard() {
    if (!window.confirm('Discard this draft? It comes back only when the footage changes.')) return
    setBusy(true)
    api
      .cancelReview(renderId)
      .then(onDiscarded)
      .catch((e: unknown) => setError(message(e)))
      .finally(() => setBusy(false))
  }

  if (!data) return <p role={error ? 'alert' : undefined}>{error || 'Loading the segments…'}</p>

  const total = slots.reduce((n, s) => n + s.candidates.length, 0)

  return (
    <section className="review" aria-labelledby="review-title">
      <div className="review-head">
        <h2 id="review-title">Choose the segments</h2>
        <div className="review-modes" role="group" aria-label="How to choose">
          <button
            type="button"
            aria-pressed={mode === 'manual'}
            className={mode === 'manual' ? 'review-primary' : undefined}
            onClick={() => setMode('manual')}
          >
            Manual
          </button>
          <button
            type="button"
            aria-pressed={mode === 'mix'}
            className={mode === 'mix' ? 'review-primary' : undefined}
            onClick={() => setMode('mix')}
          >
            Mix (swipe)
          </button>
        </div>
      </div>

      <p className="review-muted">
        The video lasts {Math.round(data.seconds)} s and has {data.needed} slots, one shot each. We found{' '}
        {total} segments to choose from, up to {Math.max(...slots.map((s) => s.candidates.length))} per slot.
        Keep one segment for each slot.
      </p>

      {error && <p role="alert">{error}</p>}

      <TemplatePicker data={data} onChange={restyle} />

      {mode === 'manual' ? (
        <Manual slots={slots} onDecide={decide} />
      ) : (
        <Mix slots={slots} needed={data.needed} filled={summary.kept} onDecide={decide} onUndo={undo} canUndo={undoable} />
      )}

      <div className="review-finish">
        <p role="status">
          <strong>
            {summary.kept} of {data.needed} slots chosen.
          </strong>{' '}
          {summary.empty.length > 0 ? (
            <span role="alert">
              Every segment of slot {list(summary.empty)} was rejected, so the video can't be made. Take a
              rejection back.
            </span>
          ) : summary.automatic.length > 0 ? (
            <>
              Slot {list(summary.automatic)} {summary.automatic.length === 1 ? 'is' : 'are'} left open and will
              get the best segment you haven't rejected.
            </>
          ) : (
            'Every slot has your choice.'
          )}{' '}
          A slot can't have two segments: choosing another one replaces the first.
        </p>
        <div className="review-actions">
          <button
            type="button"
            className="review-primary"
            onClick={finish}
            disabled={busy || summary.empty.length > 0}
          >
            Render
          </button>
          <button type="button" onClick={discard} disabled={busy}>
            Discard
          </button>
        </div>
      </div>
    </section>
  )
}

/** The template of the video, with the one that suits this draft marked, and the title. */
function TemplatePicker({ data, onChange }: { data: ReviewData; onChange: (changes: Partial<Style>) => void }) {
  const { style, templates, suggestion } = data
  const chosen = templates.find((t) => t.id === style.template)
  const suggested = templates.find((t) => t.id === suggestion.template)
  return (
    <div className="review-template">
      <label>
        <span>Template</span>
        <select value={style.template} onChange={(e) => onChange({ template: e.target.value })}>
          {templates.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
              {t.id === suggestion.template && ' (suggested)'}
            </option>
          ))}
        </select>
      </label>
      <label>
        <span>Title on the video</span>
        <input
          type="text"
          maxLength={60}
          defaultValue={style.title ?? ''}
          placeholder="Up to the template"
          onBlur={(e) => {
            const title = e.target.value.trim() || null
            if (title !== style.title) onChange({ title })
          }}
        />
      </label>
      <p className="review-muted">
        {chosen?.description}
        {suggested && suggested.id !== style.template && (
          <>
            {' '}
            <strong>Suggested: {suggested.name}.</strong> {suggestion.reason}
          </>
        )}
      </p>
    </div>
  )
}

/** A preview of the part of a clip a segment uses, repeating. */
function SegmentVideo({
  segment,
  autoPlay = false,
  className,
}: {
  segment: Segment
  autoPlay?: boolean
  className?: string
}) {
  const ref = useRef<HTMLVideoElement>(null)
  const [muted, setMuted] = useState(true)
  const { clip_start: start, clip_end: end } = segment

  // The #t fragment lets the browser fetch only that part of the copy.
  const src = `${api.previewUrl(segment.clip_id)}#t=${start.toFixed(2)},${end.toFixed(2)}`

  function restart(video: HTMLVideoElement) {
    if (video.currentTime >= end - 0.05 || video.currentTime < start - 0.5) {
      video.currentTime = start
      if (autoPlay) void video.play().catch(() => undefined)
      else video.pause()
    }
  }

  return (
    <div className={`review-video ${className ?? ''}`}>
      <video
        ref={ref}
        src={src}
        muted={muted}
        autoPlay={autoPlay}
        controls={!autoPlay}
        playsInline
        preload="metadata"
        onTimeUpdate={(e) => restart(e.currentTarget)}
        onEnded={(e) => restart(e.currentTarget)}
      />
      {autoPlay && (
        <button
          type="button"
          className="review-sound"
          aria-pressed={!muted}
          onPointerDown={(e) => e.stopPropagation()}
          onClick={() => setMuted((m) => !m)}
        >
          {muted ? 'Sound off' : 'Sound on'}
        </button>
      )}
    </div>
  )
}

const percent = (score: number) => `${Math.round(score * 100)}%`

function Manual({ slots, onDecide }: { slots: Slot[]; onDecide: (changes: Change) => void }) {
  function keep(slot: Slot, segment: Segment) {
    if (segment.decision === 'keep') return onDecide({ [segment.id]: null })
    const changes: Change = { [segment.id]: 'keep' }
    // One segment per slot: the one kept before is let go.
    for (const other of slot.candidates) if (other.decision === 'keep') changes[other.id] = null
    onDecide(changes)
  }

  const reject = (segment: Segment) =>
    onDecide({ [segment.id]: segment.decision === 'reject' ? null : 'reject' })

  return (
    <ol className="review-slots">
      {slots.map((slot) => {
        const chosen = slot.candidates.some((c) => c.decision === 'keep')
        return (
          <li key={slot.slot} className="review-slot">
            <h3>
              Slot {slot.slot + 1}{' '}
              <span className="review-muted">
                {slot.at.toFixed(1)}–{(slot.at + slot.length).toFixed(1)} s · {slot.length.toFixed(1)} s
                {!chosen && ' · open: the best one not rejected is used'}
              </span>
            </h3>
            <ul className="review-options">
              {slot.candidates.map((segment) => (
                <li
                  key={segment.id}
                  className={`review-option review-${segment.decision ?? 'open'}`}
                >
                  <SegmentVideo segment={segment} />
                  <span>
                    <strong>{segment.from}</strong> · {percent(segment.score)}
                    {segment.suggested && <span className="review-badge">Suggested</span>}
                  </span>
                  {segment.reasons.length > 0 && (
                    <span className="review-muted">{segment.reasons.join(', ')}</span>
                  )}
                  <div className="review-buttons">
                    <button
                      type="button"
                      className={segment.decision === 'keep' ? 'review-primary' : undefined}
                      aria-pressed={segment.decision === 'keep'}
                      onClick={() => keep(slot, segment)}
                    >
                      {segment.decision === 'keep' ? 'Chosen' : 'Choose'}
                    </button>
                    <button type="button" aria-pressed={segment.decision === 'reject'} onClick={() => reject(segment)}>
                      {segment.decision === 'reject' ? 'Rejected' : 'Reject'}
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          </li>
        )
      })}
    </ol>
  )
}

type Direction = 'keep' | 'reject'

function Mix({
  slots,
  needed,
  filled,
  onDecide,
  onUndo,
  canUndo,
}: {
  slots: Slot[]
  needed: number
  filled: number
  onDecide: (changes: Change) => void
  onUndo: () => void
  canUndo: boolean
}) {
  // The cards still to see: undecided segments of slots that have nothing kept yet.
  const queue = useMemo(
    () =>
      slots.flatMap((slot) =>
        slot.candidates.some((c) => c.decision === 'keep')
          ? []
          : slot.candidates
              .filter((c) => c.decision === null)
              .map((segment) => ({
                segment,
                slot,
                // Rejecting it would leave the slot without any option.
                last: slot.candidates.every((c) => c === segment || c.decision === 'reject'),
              })),
      ),
    [slots],
  )
  const [flying, setFlying] = useState<Direction | null>(null)
  const timer = useRef<number | undefined>(undefined)
  useEffect(() => () => window.clearTimeout(timer.current), [])

  const top = queue[0]

  const swipe = useCallback(
    (direction: Direction) => {
      if (!top || flying || (direction === 'reject' && top.last)) return
      setFlying(direction)
      const id = top.segment.id
      timer.current = window.setTimeout(() => {
        onDecide({ [id]: direction })
        setFlying(null)
      }, FLY_MS)
    },
    [top, flying, onDecide],
  )

  const undo = useCallback(() => {
    if (!flying) onUndo()
  }, [flying, onUndo])

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const target = e.target as HTMLElement | null
      if (e.ctrlKey || e.metaKey || e.altKey) return
      if (target && /^(INPUT|SELECT|TEXTAREA)$/.test(target.tagName)) return
      if (e.key === 'ArrowRight') swipe('keep')
      else if (e.key === 'ArrowLeft') swipe('reject')
      else if (e.key === 'Backspace' || e.key.toLowerCase() === 'z') undo()
      else return
      e.preventDefault()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [swipe, undo])

  return (
    <div className="review-mix">
      <div className="review-progress">
        <progress value={filled} max={needed} aria-label="Slots chosen" />
        <span>
          {filled} of {needed} slots chosen · {queue.length} segment{queue.length === 1 ? '' : 's'} left to
          see
        </span>
      </div>

      <div className="review-stack" aria-live="polite">
        {top ? (
          queue
            .slice(0, 3)
            .map((item, depth) => (
              <SwipeCard
                key={item.segment.id}
                item={item}
                depth={depth}
                flying={depth === 0 ? flying : null}
                onSwipe={swipe}
              />
            ))
            .reverse()
        ) : (
          <div className="review-empty">
            {filled >= needed
              ? 'Every slot has a segment.'
              : 'No more segments to see. The open slots get the best segment you haven’t rejected.'}
          </div>
        )}
      </div>

      <div className="review-buttons review-swipe-buttons">
        <button type="button" onClick={() => swipe('reject')} disabled={!top || top.last || flying !== null}>
          ← Reject
        </button>
        <button type="button" onClick={undo} disabled={!canUndo || flying !== null}>
          Undo
        </button>
        <button
          type="button"
          className="review-primary"
          onClick={() => swipe('keep')}
          disabled={!top || flying !== null}
        >
          Keep →
        </button>
      </div>
      <p className="review-muted">
        Swipe or press the arrow keys: right keeps a segment for its slot and skips the slot's other
        segments, left rejects it. Backspace or Z undoes the last choice.
      </p>
    </div>
  )
}

function SwipeCard({
  item,
  depth,
  flying,
  onSwipe,
}: {
  item: { segment: Segment; slot: Slot; last: boolean }
  depth: number
  flying: Direction | null
  onSwipe: (direction: Direction) => void
}) {
  const { segment, slot, last } = item
  const [dx, setDx] = useState(0)
  // Where the pointer went down, while a drag lasts.
  const [grab, setGrab] = useState<number | null>(null)

  function down(e: ReactPointerEvent) {
    if (depth !== 0 || flying) return
    setGrab(e.clientX)
    e.currentTarget.setPointerCapture(e.pointerId)
  }

  function move(e: ReactPointerEvent) {
    if (grab !== null) setDx(e.clientX - grab)
  }

  function up() {
    if (grab === null) return
    setGrab(null)
    if (dx > SWIPE_DISTANCE) onSwipe('keep')
    else if (dx < -SWIPE_DISTANCE && !last) onSwipe('reject')
    setDx(0)
  }

  const offset = flying ? (flying === 'keep' ? 1 : -1) * 520 : dx
  const dragging = grab !== null
  const style =
    depth === 0
      ? {
          transform: `translateX(${offset}px) rotate(${offset / 24}deg)`,
          transition: dragging ? 'none' : `transform ${FLY_MS}ms ease, opacity ${FLY_MS}ms ease`,
          opacity: flying ? 0 : 1,
        }
      : { transform: `translateY(${depth * 10}px) scale(${1 - depth * 0.05})` }
  const leaning = flying ?? (dx > 30 ? 'keep' : dx < -30 ? 'reject' : null)

  return (
    <div
      className={`review-card${leaning ? ` review-leaning-${leaning}` : ''}`}
      style={style}
      onPointerDown={down}
      onPointerMove={move}
      onPointerUp={up}
      onPointerCancel={up}
    >
      {depth === 0 ? <SegmentVideo segment={segment} autoPlay /> : <div className="review-video" />}
      <span className="review-stamp review-stamp-keep">Keep</span>
      <span className="review-stamp review-stamp-reject">Reject</span>
      <span>
        <strong>{segment.from}</strong> · {percent(segment.score)}
        {segment.suggested && <span className="review-badge">Suggested</span>}
      </span>
      <span className="review-muted">
        Slot {slot.slot + 1} · {slot.at.toFixed(1)}–{(slot.at + slot.length).toFixed(1)} s
        {segment.reasons.length > 0 && ` · ${segment.reasons.join(', ')}`}
      </span>
      {last && depth === 0 && (
        <span className="review-muted">The other options for this slot were rejected, so this one stays.</span>
      )}
    </div>
  )
}
