import type { Camera, Concert, Group, Song } from './api'

/*
 * The replay's rules, apart from the screen: which cameras are filming at a moment,
 * which one to move to, and where to go when footage runs out. Times are seconds on a
 * group's timeline, so every camera of a group agrees on what "now" is.
 */

/** A camera that is about to end isn't worth switching to: it would end at once. */
const TAIL = 0.4

/** Where the timeline puts this camera's own clock. */
export const localTime = (c: Camera, t: number) => (t - c.offset - c.nudge) / c.rate

/** The timeline time of a moment in this camera's own clock. */
export const groupTime = (c: Camera, local: number) => c.offset + c.nudge + local * c.rate

/** Does the camera have footage at timeline time `t`? */
export function covers(c: Camera, t: number): boolean {
  const lt = localTime(c, t)
  return lt >= 0 && lt <= c.duration - TAIL
}

export const camerasAt = (group: Group, t: number) => group.clips.filter((c) => covers(c, t))

/** The camera to watch at `t`: `prefer` if it still has footage, else the surest. */
export function pickCamera(group: Group, t: number, prefer?: string | null): Camera | null {
  const open = camerasAt(group, t)
  return open.find((c) => c.id === prefer) ?? open.reduce<Camera | null>((a, c) => (!a || c.confidence > a.confidence ? c : a), null)
}

/** The camera after `current` among those filming now, wrapping round: Change POV. */
export function nextCamera(group: Group, t: number, current: string | null): Camera | null {
  const open = camerasAt(group, t)
  if (open.length === 0) return null
  const at = open.findIndex((c) => c.id === current)
  return open[(at + 1) % open.length]
}

/** The first moment after `t`, no later than `limit`, when some camera has footage. */
export function nextFootage(group: Group, t: number, limit: number): number | null {
  let best: number | null = null
  for (const c of group.clips) {
    const begins = Math.max(groupTime(c, 0), t)
    if (begins <= limit && covers(c, begins + 0.01) && (best === null || begins < best)) best = begins
  }
  return best
}

/** Where to start a song: its first moment, or the first moment there is footage. */
export function songStart(group: Group, song: Song): number | null {
  return pickCamera(group, song.start) ? song.start : nextFootage(group, song.start, song.end)
}

/** The song before (-1) or after (1) `song` that has footage to play, if any. */
export function neighbour(
  concert: Concert,
  groupOf: (s: Song) => Group,
  song: Song,
  way: 1 | -1,
): Song | null {
  let at = concert.segments.findIndex((s) => s.id === song.id) + way
  for (; at >= 0 && at < concert.segments.length; at += way) {
    const candidate = concert.segments[at]
    if (songStart(groupOf(candidate), candidate) !== null) return candidate
  }
  return null
}

export const songTitle = (s: Song) => s.title?.trim() || 'Untitled song'

export function clock(seconds: number): string {
  const total = Math.max(0, Math.round(seconds))
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  const pad = (n: number) => String(n).padStart(2, '0')
  return h > 0 ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`
}
