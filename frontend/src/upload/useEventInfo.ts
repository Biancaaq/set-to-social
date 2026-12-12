import { useEffect, useState } from 'react'
import { type EventInfo, NetworkError, getEvent } from './api'

/** Loads the event's public details, retrying while the API is unreachable. */
export function useEventInfo(hashtag: string) {
  const [event, setEvent] = useState<EventInfo | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)

  useEffect(() => {
    if (!hashtag) return // The staff screens are still picking the event.
    let cancelled = false
    let timer: number | undefined
    const load = () => {
      getEvent(hashtag)
        .then((info) => !cancelled && setEvent(info))
        .catch((e: unknown) => {
          if (cancelled) return
          if (e instanceof NetworkError) timer = window.setTimeout(load, 2000)
          else setLoadError(e instanceof Error ? e.message : 'Something went wrong.')
        })
    }
    load()
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [hashtag])

  return { event, loadError }
}
