import { type CSSProperties, type PointerEvent, useEffect, useRef, useState } from 'react'
import { ClipArt } from '../ui/ClipArt'
import { Pill } from '../ui/Pill'
import { Link } from '../ui/router'
import type { WrappedCard } from './WrappedCards'
import './wrapped.css'

const CARD_MS = 6500

export function WrappedStory({ cards, title, subtitle, sample = false }: {
  cards: WrappedCard[]; title: string; subtitle: string; sample?: boolean
}) {
  const [index, setIndex] = useState(0)
  const [paused, setPaused] = useState(false)
  const held = useRef<{ x: number; y: number } | null>(null)

  const active = Math.min(index, cards.length - 1)
  const go = (step: number) => setIndex((i) => Math.max(0, Math.min(cards.length - 1, i + step)))

  // Move on by itself, unless held down or on the last card.
  useEffect(() => {
    if (!sample || paused || active === cards.length - 1 || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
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
    held.current = { x: e.clientX, y: e.clientY }
    setPaused(true)
  }
  const up = (e: PointerEvent<HTMLDivElement>) => {
    if (held.current === null) return
    const dx = e.clientX - held.current.x
    const dy = e.clientY - held.current.y
    held.current = null
    setPaused(false)
    if (Math.abs(dy) > 25 && Math.abs(dy) > Math.abs(dx)) return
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
          {sample && <span className="wr-sample-badge">Simulated data</span>}
          <div className="wr-controls">
            <Pill size="sm" variant="ghost" onClick={() => go(-1)} disabled={active === 0}>Back</Pill>
            <span>{active + 1} / {cards.length}</span>
            <Pill size="sm" variant="ghost" onClick={() => go(1)} disabled={active === cards.length - 1}>Next</Pill>
          </div>
        </footer>
      </div>
      <p className="wrapped-hint">{sample ? 'Tap to go on. Hold to pause. Arrow keys work too.' : 'Tap, swipe, or use the arrow keys to browse'}</p>
    </main>
  )
}
