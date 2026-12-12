import type { ButtonHTMLAttributes, PointerEvent, ReactNode } from 'react'
import { Link } from './router'

type Variant = 'primary' | 'ghost' | 'soft' | 'violet'
type Size = 'sm' | 'md' | 'lg'

type Common = { variant?: Variant; size?: Size; children: ReactNode; className?: string }

function classes({ variant = 'primary', size = 'md', className }: Common) {
  return ['pill', `pill-${variant}`, size !== 'md' && `pill-${size}`, className].filter(Boolean).join(' ')
}

/** Sets where the hover fill starts growing from: the point the pointer came in. */
function trackPointer(e: PointerEvent<HTMLElement>) {
  const el = e.currentTarget
  const box = el.getBoundingClientRect()
  el.style.setProperty('--x', `${e.clientX - box.left}px`)
  el.style.setProperty('--y', `${e.clientY - box.top}px`)
}

export function Pill(props: Common & ButtonHTMLAttributes<HTMLButtonElement>) {
  const { variant, size, className, children, ...rest } = props
  return (
    <button
      type="button"
      className={classes({ variant, size, className, children })}
      onPointerEnter={trackPointer}
      onPointerLeave={trackPointer}
      {...rest}
    >
      {children}
    </button>
  )
}

export function PillLink(props: Common & { to: string; external?: boolean; 'aria-label'?: string }) {
  const { variant, size, className, children, to, external, ...rest } = props
  const shared = {
    className: classes({ variant, size, className, children }),
    onPointerEnter: trackPointer,
    onPointerLeave: trackPointer,
    ...rest,
  }
  if (external) return <a href={to} target="_blank" rel="noreferrer" {...shared}>{children}</a>
  return <Link to={to} {...shared}>{children}</Link>
}
