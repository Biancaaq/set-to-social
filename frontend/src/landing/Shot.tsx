import { type CSSProperties, type ReactNode, useEffect, useRef, useState } from 'react'
import { ClipArt } from '../ui/ClipArt'
import type { FestivalShot } from './festivalMedia'
import { markBroken, stillOf, useBrokenFiles } from './useFestivalShots'

/*
 * A real festival photo or clip in the place of a ClipArt, falling back to it.
 *
 * `motion`: 'still' shows the photo or the poster only; 'play' also loops a video while
 * it's on screen; 'hold' keeps the video there, paused on its frame.
 */
export function Shot({
  shot,
  seed,
  className = '',
  style,
  children,
  motion = 'still',
  live = motion === 'play',
  alt = shot?.alt ?? '',
  eager = false,
}: {
  shot?: FestivalShot
  /** Draws the stand-in (see ClipArt). */
  seed: number
  className?: string
  style?: CSSProperties
  children?: ReactNode
  motion?: 'still' | 'play' | 'hold'
  /** Sweep the stand-in's beams. */
  live?: boolean
  /** Pass '' where the picture is only decoration. */
  alt?: string
  /** Load now rather than when scrolled near. */
  eager?: boolean
}) {
  const failed = useBrokenFiles()
  const [box, setBox] = useState<HTMLDivElement | null>(null)
  const [onScreen, setOnScreen] = useState(false)
  const video = useRef<HTMLVideoElement>(null)

  const poster = shot && stillOf(shot)
  const still = poster && !failed.has(poster) ? poster : undefined
  const clip = motion !== 'still' && shot?.kind === 'video' && !failed.has(shot.src) ? shot.src : undefined
  const playing = motion === 'play' && onScreen

  useEffect(() => {
    if (!box || motion === 'still') return
    const observer = new IntersectionObserver(([entry]) => setOnScreen(entry.isIntersecting))
    observer.observe(box)
    return () => observer.disconnect()
  }, [box, motion])

  useEffect(() => {
    const el = video.current
    if (!el) return
    // The browser may refuse (data saver, low power): the poster stays.
    if (playing) el.play().catch(() => {})
    else el.pause()
  }, [playing, clip])

  if (!still && !clip) {
    return (
      <ClipArt seed={seed} className={className} style={style} live={live}>
        {children}
      </ClipArt>
    )
  }

  return (
    <div ref={setBox} className={`shot ${playing ? 'is-live' : ''} ${className}`} style={style}>
      {still && (
        <img
          src={still}
          alt={alt}
          loading={eager ? 'eager' : 'lazy'}
          fetchPriority={eager ? 'low' : 'auto'}
          decoding="async"
          draggable={false}
          onError={() => markBroken(still)}
        />
      )}
      {clip && (
        <video
          ref={video}
          src={clip}
          muted
          loop
          playsInline
          preload="none"
          disablePictureInPicture
          // The poster's alt text already describes it.
          aria-hidden={still || !alt ? true : undefined}
          aria-label={still ? undefined : alt || undefined}
          onError={() => markBroken(clip)}
        />
      )}
      {children}
    </div>
  )
}

/** Who made it and under which licence, linked to where it came from. */
export function Credit({ shot }: { shot: FestivalShot }) {
  return (
    <a className="credit" href={shot.sourceUrl} target="_blank" rel="noreferrer">
      {shot.kind === 'video' ? 'Video' : 'Photo'}: {shot.credit} · {shot.license}
    </a>
  )
}
