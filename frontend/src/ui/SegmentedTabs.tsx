import { type KeyboardEvent, useLayoutEffect, useRef, useState } from 'react'
import './segmentedTabs.css'

/**
 * A pill track of tabs. The active pill slides to the chosen tab. Arrow keys move
 * between tabs, as in the ARIA tabs pattern.
 */
export function SegmentedTabs<T extends string>({
  tabs,
  value,
  onChange,
  label,
  idPrefix,
}: {
  tabs: { id: T; label: string; title?: string }[]
  value: T
  onChange: (id: T) => void
  label: string
  idPrefix: string
}) {
  const track = useRef<HTMLDivElement>(null)
  const [indicator, setIndicator] = useState({ left: 0, width: 0 })

  useLayoutEffect(() => {
    const measure = () => {
      const el = track.current?.querySelector<HTMLElement>(`[data-id="${value}"]`)
      if (el) setIndicator({ left: el.offsetLeft, width: el.offsetWidth })
    }
    measure()
    window.addEventListener('resize', measure)
    return () => window.removeEventListener('resize', measure)
  }, [value])

  const onKey = (e: KeyboardEvent) => {
    const i = tabs.findIndex((t) => t.id === value)
    const next = e.key === 'ArrowRight' ? i + 1 : e.key === 'ArrowLeft' ? i - 1 : null
    if (next === null) return
    e.preventDefault()
    const tab = tabs[(next + tabs.length) % tabs.length]
    onChange(tab.id)
    track.current?.querySelector<HTMLElement>(`[data-id="${tab.id}"]`)?.focus()
  }

  return (
    <div className="seg" role="tablist" aria-label={label} ref={track} onKeyDown={onKey}>
      <span className="seg-indicator" style={{ transform: `translateX(${indicator.left}px)`, width: indicator.width }} aria-hidden />
      {tabs.map((tab) => (
        <button
          key={tab.id}
          type="button"
          role="tab"
          id={`${idPrefix}-tab-${tab.id}`}
          aria-controls={`${idPrefix}-panel`}
          aria-selected={tab.id === value}
          tabIndex={tab.id === value ? 0 : -1}
          data-id={tab.id}
          title={tab.title}
          className="seg-tab"
          onClick={() => onChange(tab.id)}
        >
          {tab.label}
        </button>
      ))}
    </div>
  )
}
