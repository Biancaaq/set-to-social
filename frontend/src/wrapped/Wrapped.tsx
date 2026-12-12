import { type CSSProperties, type PointerEvent, type ReactNode, useEffect, useRef, useState } from 'react'
import { EVENT, WRAPPED } from '../demo/data'
import { ClipArt } from '../ui/ClipArt'
import { Pill } from '../ui/Pill'
import { Link } from '../ui/router'
import './wrapped.css'

// Each card stays this long before the story moves on.
const CARD_MS = 6500

type Card = { bg: string; ink: string; body: ReactNode; label: string }

const w = WRAPPED

const CARDS: Card[] = [
  {
    label: 'Your night in numbers',
    bg: 'var(--violet)',
    ink: '#fff',
    body: (
      <>
        <p className="wr-kicker">Your night in numbers</p>
        <div className="wr-numbers">
          <p>
            <span className="display wr-big">{w.clips}</span> clips
          </p>
          <p>
            <span className="display wr-big">{w.minutes}</span> minutes filmed
          </p>
          <p>
            <span className="display wr-big">{w.songs.length}</span> songs covered
          </p>
        </div>
      </>
    ),
  },
  {
    label: 'Songs you filmed',
    bg: 'var(--yellow)',
    ink: '#000',
    body: (
      <>
        <p className="wr-kicker">Songs you filmed</p>
        <ol className="wr-songs">
          {EVENT.setlist.map((item) => (
            <li key={item.song} className={w.songs.includes(item.song) ? 'is-yours' : ''}>
              <span className="display">{item.song}</span>
            </li>
          ))}
        </ol>
      </>
    ),
  },
  {
    label: 'Your best shot',
    bg: '#000',
    ink: '#fff',
    body: (
      <>
        <ClipArt seed={w.bestShot.seed} className="wr-shot" />
        <div className="wr-shot-copy">
          <p className="wr-kicker">Your best shot</p>
          <p className="display wr-title">
            {w.bestShot.song}, {w.bestShot.at}
          </p>
          <p className="wr-chips">
            {w.bestShot.reasons.map((r) => (
              <span key={r} className="chip">
                {r}
              </span>
            ))}
          </p>
        </div>
      </>
    ),
  },
  {
    label: 'Did you make the cut?',
    bg: 'var(--green)',
    ink: '#000',
    body: (
      <>
        <p className="wr-kicker">Did you make the cut?</p>
        <p className="display wr-huge">Yes.</p>
        <p className="wr-text">
          <strong>{w.madeTheCut.seconds} seconds</strong> of the official {w.madeTheCut.clip} clip are yours,
          alongside {w.madeTheCut.others} other people.
        </p>
        <ClipArt seed={w.madeTheCut.seed} className="wr-mini" />
      </>
    ),
  },
  {
    label: 'Your reward',
    bg: 'var(--pink)',
    ink: '#fff',
    body: (
      <>
        <p className="wr-kicker">Your reward</p>
        <p className="display wr-title">{w.reward.title}</p>
        <p className="wr-code">{w.reward.code}</p>
        <p className="wr-text">Show this at the bar. It works once, until {w.reward.until}.</p>
      </>
    ),
  },
]

export default function Wrapped() {
  const [index, setIndex] = useState(0)
  const [paused, setPaused] = useState(false)
  const held = useRef<number | null>(null)

  const go = (step: number) => setIndex((i) => Math.max(0, Math.min(CARDS.length - 1, i + step)))

  // Move on by itself, unless held down or on the last card.
  useEffect(() => {
    if (paused || index === CARDS.length - 1) return
    const timer = window.setTimeout(() => setIndex((i) => i + 1), CARD_MS)
    return () => window.clearTimeout(timer)
  }, [index, paused])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'ArrowRight' || e.key === ' ') go(1)
      if (e.key === 'ArrowLeft') go(-1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // Tap the left third to go back, elsewhere to go on; hold to pause; swipe also works.
  const down = (e: PointerEvent<HTMLDivElement>) => {
    held.current = e.clientX
    setPaused(true)
  }
  const up = (e: PointerEvent<HTMLDivElement>) => {
    if (held.current === null) return
    const dx = e.clientX - held.current
    held.current = null
    setPaused(false)
    if (Math.abs(dx) > 50) return go(dx < 0 ? 1 : -1)
    const box = e.currentTarget.getBoundingClientRect()
    go(e.clientX - box.left < box.width / 3 ? -1 : 1)
  }

  const card = CARDS[index]

  return (
    <main className="wrapped">
      <ClipArt seed={4} className="wrapped-backdrop" live={false} />
      <div className="wrapped-phone" style={{ '--bg': card.bg, '--ink': card.ink } as CSSProperties}>
        <div className="wr-bars" aria-hidden>
          {CARDS.map((c, i) => (
            <span key={c.label} className={i < index ? 'is-done' : i === index ? 'is-now' : ''}>
              <i style={{ animationDuration: `${CARD_MS}ms`, animationPlayState: paused ? 'paused' : 'running' }} />
            </span>
          ))}
        </div>
        <header className="wr-head">
          <span className="wr-avatar" aria-hidden>
            {w.handle[1].toUpperCase()}
          </span>
          <span>
            <strong>{w.handle}</strong>
            <small>
              #{EVENT.hashtag} · {EVENT.date}
            </small>
          </span>
          <Link to="/" className="wr-close" aria-label="Close">
            ×
          </Link>
        </header>

        <div
          className="wr-card"
          key={index}
          onPointerDown={down}
          onPointerUp={up}
          onPointerCancel={() => {
            held.current = null
            setPaused(false)
          }}
          role="group"
          aria-roledescription="story card"
          aria-label={`${index + 1} of ${CARDS.length}: ${card.label}`}
        >
          {card.body}
        </div>

        <footer className="wr-foot">
          <span className="demo-note">Sample Wrapped</span>
          {index === CARDS.length - 1 ? (
            <Pill size="sm" disabled title="Video export isn't built yet">
              Share as video
            </Pill>
          ) : (
            <Pill size="sm" variant="ghost" onClick={() => go(1)}>
              Next
            </Pill>
          )}
        </footer>
      </div>
      <p className="wrapped-hint">Tap to go on · hold to pause · arrow keys work too</p>
    </main>
  )
}
