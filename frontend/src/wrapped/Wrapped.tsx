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
  return <WrappedStory cards={CARDS} title={w.handle} subtitle={`#${EVENT.hashtag} · ${EVENT.date}`} sample />
}

export function WrappedStory({ cards, title, subtitle, sample = false }: {
  cards: Card[]; title: string; subtitle: string; sample?: boolean
}) {
  const [index, setIndex] = useState(0)
  const [paused, setPaused] = useState(false)
  const held = useRef<number | null>(null)

  const active = Math.min(index, cards.length - 1)
  const go = (step: number) => setIndex((i) => Math.max(0, Math.min(cards.length - 1, i + step)))

  // Move on by itself, unless held down or on the last card.
  useEffect(() => {
    if (!sample || paused || active === cards.length - 1) return
    const timer = window.setTimeout(() => setIndex(active + 1), CARD_MS)
    return () => window.clearTimeout(timer)
  }, [active, paused, cards.length, sample])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'ArrowRight' || e.key === 'ArrowLeft' ||
          (sample && e.key === ' ' && e.target === document.body)) {
        const step = e.key === 'ArrowLeft' ? -1 : 1
        setIndex(i => Math.max(0, Math.min(cards.length - 1, i + step)))
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [cards.length, sample])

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

  const card = cards[active]

  return (
    <main className="wrapped">
      <ClipArt seed={4} className="wrapped-backdrop" live={false} />
      <div className="wrapped-phone" style={{ '--bg': card.bg, '--ink': card.ink } as CSSProperties}>
        <div className="wr-bars" aria-hidden>
          {cards.map((c, i) => (
            <span key={c.label} className={i < active ? 'is-done' : i === active ? 'is-now' : ''}>
              <i style={{ animationDuration: `${CARD_MS}ms`, animationPlayState: paused || !sample ? 'paused' : 'running' }} />
            </span>
          ))}
        </div>
        <header className="wr-head">
          <span className="wr-avatar" aria-hidden>
            {title.replace(/^@/, '').slice(0, 1).toUpperCase()}
          </span>
          <span>
            <strong>{title}</strong>
            <small>{subtitle}</small>
          </span>
          <Link to={sample ? '/' : '/my-videos'} className="wr-close" aria-label="Close">
            ×
          </Link>
        </header>

        <div
          className="wr-card"
          key={active}
          onPointerDown={down}
          onPointerUp={up}
          onPointerCancel={() => {
            held.current = null
            setPaused(false)
          }}
          role="group"
          aria-roledescription="story card"
          aria-label={`${active + 1} of ${cards.length}: ${card.label}`}
        >
          {card.body}
        </div>

        <footer className="wr-foot">
          {sample ? <span className="demo-note">Sample Wrapped</span> : <span>{active + 1} / {cards.length}</span>}
          {sample && active === cards.length - 1 ? (
            <Pill size="sm" disabled title="Video export isn't built yet">
              Share as video
            </Pill>
          ) : active < cards.length - 1 && (
            <Pill size="sm" variant="ghost" onClick={() => go(1)}>
              Next
            </Pill>
          )}
        </footer>
      </div>
      <p className="wrapped-hint">{sample ? 'Tap to go on · hold to pause · arrow keys work too' : 'Tap, swipe, or use the arrow keys to browse'}</p>
    </main>
  )
}
