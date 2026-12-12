import { useSyncExternalStore } from 'react'

/*
 * A small router on the History API. The app has a handful of screens, so a route
 * table in App.tsx and <Link> (router.tsx) are enough, without a routing library.
 */

const listeners = new Set<() => void>()

function subscribe(listener: () => void) {
  listeners.add(listener)
  window.addEventListener('popstate', listener)
  return () => {
    listeners.delete(listener)
    window.removeEventListener('popstate', listener)
  }
}

export function usePath(): string {
  return useSyncExternalStore(subscribe, () => window.location.pathname)
}

export function navigate(to: string) {
  if (to === window.location.pathname + window.location.hash) return
  window.history.pushState({}, '', to)
  listeners.forEach((listener) => listener())
  const hash = to.split('#')[1]
  if (!hash) {
    window.scrollTo({ top: 0, behavior: 'instant' })
    return
  }
  // The target may be on the screen that's about to render: look after two frames.
  requestAnimationFrame(() =>
    requestAnimationFrame(() => document.getElementById(hash)?.scrollIntoView({ behavior: 'smooth' })),
  )
}
