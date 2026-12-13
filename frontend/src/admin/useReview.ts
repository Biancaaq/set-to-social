import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import * as api from './api'
import type { Decision, Review as ReviewData, Segment, Slot, Style } from './api'

const message = (e: unknown) => (e instanceof Error ? e.message : 'Something went wrong.')

export type Change = Record<number, Decision>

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

/** The cards still to see: undecided segments of slots that have nothing kept yet. */
export function swipeQueue(slots: Slot[]): { segment: Segment; slot: Slot; last: boolean }[] {
  return slots.flatMap((slot) =>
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
  )
}

/** A draft's segments, the choices made about them, and saving those choices. */
export function useReview(renderId: number) {
  const [data, setData] = useState<ReviewData | null>(null)
  const [slots, setSlots] = useState<Slot[]>([])
  // The same slots for code that runs between renders (decisions in quick succession).
  const current = useRef<Slot[]>([])
  const show = useCallback((next: Slot[]) => {
    current.current = next
    setSlots(next)
  }, [])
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

  function finish(onFinished: () => void) {
    setBusy(true)
    saving.current
      .then(() => api.finishSelection(renderId))
      .then(onFinished)
      .catch((e: unknown) => setError(message(e)))
      .finally(() => setBusy(false))
  }

  function discard(onDiscarded: () => void) {
    if (!window.confirm('Discard this draft? It comes back only when the footage changes.')) return
    setBusy(true)
    api
      .cancelReview(renderId)
      .then(onDiscarded)
      .catch((e: unknown) => setError(message(e)))
      .finally(() => setBusy(false))
  }

  return { data, slots, summary, error, busy, decide, undo, undoable, restyle, finish, discard }
}
