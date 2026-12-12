import { type RefObject, useEffect, useRef } from 'react'

/**
 * Writes how far the page has scrolled through `ref`'s element to the CSS variable
 * --p on it: 0 when its top reaches the top of the screen, 1 when its bottom reaches
 * the bottom. Styles read --p, so scroll-driven motion never re-renders React.
 *
 * Writing --p restyles everything inside the element, so it's written once per frame
 * at most, and only when it changed: past the element, scrolling costs nothing.
 */
export function useScrollProgress(ref: RefObject<HTMLElement | null>, onProgress?: (p: number) => void) {
  const callback = useRef(onProgress)
  useEffect(() => {
    callback.current = onProgress
  })

  useEffect(() => {
    const el = ref.current
    if (!el) return
    let frame = 0
    let last = ''
    const update = () => {
      frame = 0
      const box = el.getBoundingClientRect()
      const travel = box.height - window.innerHeight
      const p = travel > 0 ? Math.min(1, Math.max(0, -box.top / travel)) : 0
      const value = p.toFixed(4)
      if (value === last) return
      last = value
      el.style.setProperty('--p', value)
      callback.current?.(p)
    }
    const schedule = () => {
      if (!frame) frame = requestAnimationFrame(update)
    }
    update()
    window.addEventListener('scroll', schedule, { passive: true })
    window.addEventListener('resize', schedule)
    return () => {
      cancelAnimationFrame(frame)
      window.removeEventListener('scroll', schedule)
      window.removeEventListener('resize', schedule)
    }
  }, [ref])
}
