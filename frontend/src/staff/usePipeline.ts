import { useCallback, useContext, useEffect, useRef, useState } from 'react'
import { type Dashboard, getDashboard, getEvents } from '../admin/api'
import { eventFromUrl, isBusy, withEvent } from './pipeline'
import { canUsePipeline, StaffAccessContext } from './staffAccessContext'

export type Pipeline = {
  /** '' until an event is picked, when the address doesn't name one. */
  hashtag: string
  /** The last answer, kept when a later request fails. */
  data: Dashboard | null
  error: string
  /** Asks again right away, for example after something was started. */
  refresh: () => void
}

type Latest = { hashtag: string; data: Dashboard | null; error: string }

/**
 * The event's dashboard for the staff screens, asked again every 2 s while something
 * is running (a render, a sync, clips being processed) and every 5 s otherwise.
 * Only asks when the signed-in account is an owner or admin.
 *
 * Without `?event=` it picks the event with the newest footage and puts it in the
 * address, so the next screens stay on it even if footage arrives somewhere else.
 */
export function usePipeline(): Pipeline {
  const access = useContext(StaffAccessContext)
  const enabled = canUsePipeline(access)
  const hashtag = eventFromUrl()
  const [latest, setLatest] = useState<Latest>({ hashtag, data: null, error: '' })
  const askNow = useRef<(() => void) | null>(null)

  useEffect(() => {
    if (!enabled) return
    let cancelled = false
    let timer: number | undefined
    // Each request has a number, so an answer that arrives late is ignored.
    let latestRequest = 0

    const poll = () => {
      window.clearTimeout(timer)
      const mine = ++latestRequest
      const answer = hashtag ? getDashboard(hashtag) : getEvents()
      answer
        .then((next) => {
          if (cancelled || mine !== latestRequest) return
          if (Array.isArray(next)) {
            if (!next.length) throw new Error('There are no events yet.')
            const picked = next[0].hashtag
            window.history.replaceState({}, '', withEvent(window.location.pathname, picked))
            setLatest({ hashtag: picked, data: null, error: '' }) // Runs this again for that event.
            return
          }
          setLatest({ hashtag, data: next, error: '' })
          timer = window.setTimeout(poll, isBusy(next) ? 2000 : 5000)
        })
        .catch((e: unknown) => {
          if (cancelled || mine !== latestRequest) return
          const error = e instanceof Error ? e.message : 'Something went wrong.'
          setLatest((previous) => ({ hashtag, data: previous.hashtag === hashtag ? previous.data : null, error }))
          timer = window.setTimeout(poll, 5000)
        })
    }
    askNow.current = poll
    poll()

    return () => {
      cancelled = true
      askNow.current = null
      window.clearTimeout(timer)
    }
  }, [hashtag, enabled])

  const refresh = useCallback(() => askNow.current?.(), [])
  const current = enabled && latest.hashtag === hashtag
  return { hashtag, data: current ? latest.data : null, error: current ? latest.error : '', refresh }
}
