import { useMemo, useSyncExternalStore } from 'react'
import { FESTIVAL_MEDIA, type FestivalShot } from './festivalMedia'

/*
 * Which real pictures can be shown. A file that fails to load is remembered here, so
 * every place that used it (and its credit) moves on together, down to the drawn
 * ClipArt stand-in when nothing is left.
 */

let broken: ReadonlySet<string> = new Set()
const listeners = new Set<() => void>()

export function markBroken(url: string) {
  if (broken.has(url)) return
  broken = new Set(broken).add(url)
  listeners.forEach((listener) => listener())
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export function useBrokenFiles() {
  return useSyncExternalStore(subscribe, () => broken, () => broken)
}

/** The still picture of a shot: the photo itself, or a video's poster. */
export const stillOf = (shot: FestivalShot) => (shot.kind === 'video' ? shot.poster : shot.src)

export const festivalName = (shot: FestivalShot) => (shot.year ? `${shot.festival} ${shot.year}` : shot.festival)

const FOCUS = [/beach,?\s*please/i, /nibiru/i]

/*
 * Beach Please and Nibiru take turns at the front; other festivals join from the
 * second turn on. The first few slots on the page are the ones most people see.
 */
function order(shots: FestivalShot[]) {
  const seen = new Map<string, number>()
  return shots
    .map((shot, i) => {
      const found = FOCUS.findIndex((name) => name.test(shot.festival))
      // Photos and clips are counted apart, so clips reach the first slots too.
      const key = `${shot.kind} ${shot.festival}`
      const nth = seen.get(key) ?? 0
      seen.set(key, nth + 1)
      return { shot, turn: found < 0 ? nth + 1 : nth, rank: found < 0 ? FOCUS.length : found, i }
    })
    .sort((a, b) => a.turn - b.turn || a.rank - b.rank || a.i - b.i)
    .map((entry) => entry.shot)
}

const ORDERED = order(FESTIVAL_MEDIA)

export function useFestivalShots() {
  const failed = useBrokenFiles()
  return useMemo(
    () =>
      ORDERED.filter((shot) => {
        const still = stillOf(shot)
        return (still && !failed.has(still)) || (shot.kind === 'video' && !failed.has(shot.src))
      }),
    [failed],
  )
}

/** The shot for slot `i`, or none (a drawn stand-in) if there are fewer than `min`. */
export const pickShot = (shots: FestivalShot[], i: number, min = 1) =>
  shots.length >= min ? shots[i % shots.length] : undefined

const REDUCED = '(prefers-reduced-motion: reduce)'

function watchMotion(listener: () => void) {
  const query = window.matchMedia(REDUCED)
  query.addEventListener('change', listener)
  return () => query.removeEventListener('change', listener)
}

export function useReducedMotion() {
  return useSyncExternalStore(watchMotion, () => window.matchMedia(REDUCED).matches, () => false)
}
