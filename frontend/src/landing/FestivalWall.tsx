import { type CSSProperties, useState } from 'react'
import { Reveal } from '../ui/Reveal'
import type { FestivalShot } from './festivalMedia'
import { Credit, Shot } from './Shot'
import { festivalName, useFestivalShots, useReducedMotion } from './useFestivalShots'

/*
 * Real festival moments drifting past in rows, with everyone who made them listed
 * underneath. The credits also cover the pictures used elsewhere on the page.
 */

/** Fewer than this and there's no wall, only the credits. */
const MIN_WALL = 4
/** From this many, the pictures are split over two rows. */
const TWO_ROWS = 8
/** A row is repeated up to this many tiles, so it's wider than even a large screen. */
const MIN_ROW = 12

export function FestivalWall() {
  const shots = useFestivalShots()
  const reduced = useReducedMotion()
  const [paused, setPaused] = useState(false)
  if (!shots.length) return null

  const rows =
    shots.length < MIN_WALL
      ? []
      : shots.length < TWO_ROWS
        ? [shots]
        : [shots.filter((_, i) => i % 2 === 0), shots.filter((_, i) => i % 2 === 1)]

  return (
    <section className={`wall ${paused ? 'is-paused' : ''}`} aria-labelledby="wall-title">
      <Reveal className="wall-head wrap">
        <h2 id="wall-title" className="display display-l">
          Nights worth
          <br />
          filming
        </h2>
        {rows.length > 0 && !reduced && (
          <button type="button" className="pill pill-soft pill-sm" onClick={() => setPaused(!paused)}>
            {paused ? 'Play' : 'Pause'}
          </button>
        )}
      </Reveal>

      {rows.length > 0 && (
        <Reveal className="wall-rows">
          {rows.map((row, i) => (
            <WallRow key={i} shots={row} reverse={i % 2 === 1} paused={paused} reduced={reduced} />
          ))}
        </Reveal>
      )}

      <div className="wall-credits wrap">
        <p>
          Real festival photos and clips, some cropped to fit. SetToSocial is not affiliated with or endorsed by these
          festivals.
        </p>
        <details>
          <summary>Photo and video credits ({shots.length})</summary>
          <ul>
            {shots.map((shot) => (
              <li key={shot.id}>
                {festivalName(shot)} · <Credit shot={shot} />
              </li>
            ))}
          </ul>
        </details>
      </div>
    </section>
  )
}

function WallRow({
  shots,
  reverse,
  paused,
  reduced,
}: {
  shots: FestivalShot[]
  reverse: boolean
  paused: boolean
  reduced: boolean
}) {
  // With reduced motion the row holds still and is scrolled by hand, so nothing repeats.
  const length = reduced ? shots.length : Math.max(shots.length, MIN_ROW)
  const tiles = Array.from({ length }, (_, i) => shots[i % shots.length])
  // Two identical halves: moving by one half loops without a seam.
  const halves = reduced ? [0] : [0, 1]

  return (
    <div className="wall-row" tabIndex={reduced ? 0 : undefined}>
      <div
        className={`wall-track ${reverse ? 'is-reversed' : ''}`}
        style={{ '--time': `${length * 7}s` } as CSSProperties}
      >
        {halves.map((half) => (
          <ul key={half} aria-hidden={half > 0 || undefined}>
            {tiles.map((shot, i) => {
              const repeat = half > 0 || i >= shots.length
              return (
                <li key={i} className={`wall-tile is-${shot.orientation}`} aria-hidden={repeat || undefined}>
                  <Shot
                    shot={shot}
                    seed={i + 1}
                    className="wall-art"
                    motion={reduced ? 'still' : paused ? 'hold' : 'play'}
                    live={false}
                    alt={repeat ? '' : shot.alt}
                  />
                  <p>
                    <strong>{festivalName(shot)}</strong>
                    <span>{shot.credit}</span>
                  </p>
                </li>
              )
            })}
          </ul>
        ))}
      </div>
    </div>
  )
}
