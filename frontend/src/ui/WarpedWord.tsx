import type { CSSProperties } from 'react'

/**
 * A giant word bent in perspective, with a thick black outline so it seems to cut
 * into whatever it overlaps. Decorative: the section heading carries the meaning.
 */
export function WarpedWord({
  text,
  color,
  className = '',
  tilt = -6,
}: {
  text: string
  color: string
  className?: string
  tilt?: number
}) {
  return (
    <span className={`warped ${className}`} style={{ '--c': color, '--tilt': `${tilt}deg`, '--len': text.length } as CSSProperties} aria-hidden>
      {text}
    </span>
  )
}
