import { type CSSProperties, type ElementType, type ReactNode, useEffect, useRef } from 'react'

/**
 * Fades and lifts its content in the first time it scrolls into view (.is-in). It
 * also marks whether it's on screen now (.is-visible), which pauses looping
 * animations inside it while it isn't.
 */
export function Reveal({
  as: Tag = 'div',
  delay = 0,
  className = '',
  children,
  style,
}: {
  as?: ElementType
  delay?: number
  className?: string
  children: ReactNode
  style?: CSSProperties
}) {
  const ref = useRef<HTMLElement>(null)

  useEffect(() => {
    const el = ref.current
    if (!el) return
    const observer = new IntersectionObserver(
      ([entry]) => {
        el.classList.toggle('is-visible', entry.isIntersecting)
        if (entry.isIntersecting) el.classList.add('is-in')
      },
      { rootMargin: '0px 0px -12% 0px' },
    )
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  return (
    <Tag ref={ref} className={`reveal ${className}`} style={{ ...style, '--delay': `${delay}s` } as CSSProperties}>
      {children}
    </Tag>
  )
}
