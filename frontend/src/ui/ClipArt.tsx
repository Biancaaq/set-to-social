import type { CSSProperties, ReactNode } from 'react'
import './clipArt.css'

/*
 * A stand-in for phone footage from a concert, drawn from a seed: coloured stage
 * lights, beams that sweep slowly, and a crowd silhouette with a few raised phones.
 * Landing and demo screens use it where real clips will go, so no photos are needed.
 */

const PALETTES = [
  ['#6e60ee', '#ff3386', '#33d0ff'],
  ['#ffc533', '#ff5d4b', '#6e60ee'],
  ['#03e65b', '#33d0ff', '#6e60ee'],
  ['#ff3386', '#ffc533', '#ff5d4b'],
  ['#33d0ff', '#6e60ee', '#03e65b'],
  ['#ff5d4b', '#ff3386', '#ffc533'],
]

/** Deterministic pseudo-random numbers, so a seed always draws the same picture. */
function random(seed: number) {
  let s = seed * 9301 + 49297
  return () => {
    s = (s * 9301 + 49297) % 233280
    return s / 233280
  }
}

function crowd(seed: number): string {
  const r = random(seed + 7)
  let d = 'M0 100 L0 78 '
  let x = 0
  while (x < 100) {
    const w = 5 + r() * 6
    const h = 70 + r() * 12
    // A head and shoulders.
    d += `L${x.toFixed(1)} ${(h + 8).toFixed(1)} Q${(x + w / 2).toFixed(1)} ${(h - 6).toFixed(1)} ${(x + w).toFixed(1)} ${(h + 8).toFixed(1)} `
    // Now and then an arm up with a phone.
    if (r() > 0.72) {
      const ax = x + w * 0.7
      const top = 58 + r() * 10
      d += `L${ax.toFixed(1)} ${(h + 4).toFixed(1)} L${(ax + 1).toFixed(1)} ${top.toFixed(1)} L${(ax - 1.2).toFixed(1)} ${top.toFixed(1)} L${(ax - 1.2).toFixed(1)} ${(top - 6).toFixed(1)} L${(ax + 2.6).toFixed(1)} ${(top - 6).toFixed(1)} L${(ax + 2.6).toFixed(1)} ${top.toFixed(1)} L${(ax + 2).toFixed(1)} ${top.toFixed(1)} L${(ax + 2.2).toFixed(1)} ${(h + 4).toFixed(1)} `
    }
    x += w
  }
  return d + 'L100 100 Z'
}

/*
 * The beams only sweep while the picture is on screen (class .is-live): a page holds
 * dozens of these, and animating the ones out of view would still cost frames.
 * One shared observer watches them all.
 */
let observer: IntersectionObserver | undefined

function watch(el: HTMLDivElement | null) {
  if (!el) return
  observer ??= new IntersectionObserver(
    (entries) => entries.forEach((e) => e.target.classList.toggle('is-live', e.isIntersecting)),
    { rootMargin: '100px' },
  )
  observer.observe(el)
  return () => observer?.unobserve(el)
}

export function ClipArt({
  seed,
  className = '',
  children,
  live = true,
  style,
}: {
  seed: number
  className?: string
  children?: ReactNode
  /** Sweep the beams. Turn off for very small or many tiles. */
  live?: boolean
  style?: CSSProperties
}) {
  const r = random(seed)
  const [a, b, c] = PALETTES[seed % PALETTES.length]
  const vars = {
    '--a': a,
    '--b': b,
    '--c': c,
    '--ax': `${15 + r() * 25}%`,
    '--bx': `${55 + r() * 30}%`,
    '--tilt': `${-20 + r() * 40}deg`,
    '--speed': `${7 + r() * 6}s`,
    '--delay': `${-r() * 8}s`,
    ...style,
  } as CSSProperties

  return (
    <div ref={live ? watch : undefined} className={`clip-art ${className}`} style={vars} aria-hidden={children ? undefined : true}>
      <div className="clip-art-beams" />
      <svg className="clip-art-crowd" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden>
        <path d={crowd(seed)} />
      </svg>
      <div className="clip-art-grain" />
      {children}
    </div>
  )
}
