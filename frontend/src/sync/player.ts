import type { SyncClip, SyncGroup } from './api'

/**
 * Plays the clips of one group together on a shared timeline.
 *
 * The timeline clock normally follows the video the viewer is listening to, and that
 * video is never moved or sped up, so the sound doesn't stutter. Every other video
 * follows the clock: a little faster or slower when it is slightly off, and only
 * moved when it is far off. When the listened clip isn't playing (it hasn't started,
 * or is still loading) the clock runs on its own.
 */

/** Largest staff correction, in seconds (spec IV-5). */
export const MAX_NUDGE = 0.2

const HARD_SEEK = 0.4 // further off than this, a video is moved
const DEADBAND = 0.02 // closer than this, a video is left alone
const SPEED_RANGE = 0.08 // a drifting video is sped up or slowed down by at most this
const LEAD = 0.06 // a video that starts playing is a moment ahead, to cover its start-up
const FOLLOW_WITHIN = 0.1 // the clock follows the listened video once it is this close

export type Live = {
  t: number
  playing: boolean
  speed: number
  last: number
  follow: boolean
  listening: string
  nudges: Record<string, number>
}

export type Videos = Map<string, HTMLVideoElement>

/** The clip to hear at first: the reference clip, or the surest match. */
export function defaultListener(group: SyncGroup): string {
  if (group.reference) return group.reference
  return group.clips.reduce((best, c) => (c.confidence > best.confidence ? c : best)).id
}

export function newLive(group: SyncGroup, nudges: Record<string, number>): Live {
  return { t: 0, playing: false, speed: 1, last: 0, follow: false, listening: defaultListener(group), nudges }
}

/** Where the timeline puts this clip's own clock right now. */
export function localTime(clip: SyncClip, t: number, nudge: number): number {
  return (t - clip.offset - nudge) / clip.rate
}

const clamp = (x: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, x))

function syncVideos(group: SyncGroup, live: Live, videos: Videos, seek: boolean) {
  for (const clip of group.clips) {
    const video = videos.get(clip.id)
    if (!video) continue
    const lt = localTime(clip, live.t, live.nudges[clip.id] ?? 0)

    if (lt < 0 || lt > clip.duration) {
      if (!video.paused) video.pause()
      // Waiting for its turn, ready at the first frame.
      if (lt < 0 && video.currentTime > 0.05) video.currentTime = 0
      continue
    }

    const base = live.speed / clip.rate
    if (!live.playing) {
      if (!video.paused) video.pause()
      if (Math.abs(video.currentTime - lt) > 0.03) video.currentTime = lt
      continue
    }
    if (video.paused) {
      video.currentTime = Math.min(lt + LEAD, clip.duration)
      video.playbackRate = base
      video.play().catch(() => {})
      continue
    }
    if (seek) {
      video.currentTime = lt
      video.playbackRate = base
      continue
    }
    if (clip.id === live.listening && live.follow) {
      video.playbackRate = base
      continue
    }
    const drift = video.currentTime - lt // positive: the video is ahead
    if (Math.abs(drift) > HARD_SEEK) {
      if (!video.seeking) video.currentTime = lt
    } else if (Math.abs(drift) > DEADBAND) {
      video.playbackRate = base * (1 - clamp(drift * 0.6, -SPEED_RANGE, SPEED_RANGE))
    } else {
      video.playbackRate = base
    }
  }
}

/** One animation frame. Returns true when playback has just reached the end. */
export function step(group: SyncGroup, live: Live, videos: Videos, now: number): boolean {
  const dt = Math.min((now - live.last) / 1000, 0.25)
  live.last = now
  let ended = false

  if (live.playing) {
    live.t += dt * live.speed
    const leader = group.clips.find((c) => c.id === live.listening)
    const video = leader && videos.get(leader.id)
    if (leader && video) {
      const nudge = live.nudges[leader.id] ?? 0
      const lt = localTime(leader, live.t, nudge)
      const usable = lt >= 0 && lt <= leader.duration && !video.paused && !video.seeking && video.readyState >= 3
      if (!usable) live.follow = false
      else if (!live.follow && Math.abs(video.currentTime - lt) < FOLLOW_WITHIN) live.follow = true
      if (live.follow) live.t = leader.offset + nudge + video.currentTime * leader.rate
    }
    if (live.t >= group.duration) {
      live.t = group.duration
      live.playing = false
      ended = true
    }
  }
  syncVideos(group, live, videos, false)
  return ended
}

export function seek(group: SyncGroup, live: Live, videos: Videos, t: number) {
  live.t = clamp(t, 0, group.duration)
  live.follow = false
  syncVideos(group, live, videos, true)
}

export function play(group: SyncGroup, live: Live, videos: Videos, now: number) {
  if (live.t >= group.duration) live.t = 0
  live.playing = true
  live.follow = false
  live.last = now
  syncVideos(group, live, videos, false)
}

export function pause(group: SyncGroup, live: Live, videos: Videos) {
  live.playing = false
  live.follow = false
  syncVideos(group, live, videos, false)
}

/** Applies changed speed, nudges or listened clip to the videos straight away. */
export function refresh(group: SyncGroup, live: Live, videos: Videos) {
  syncVideos(group, live, videos, false)
}
