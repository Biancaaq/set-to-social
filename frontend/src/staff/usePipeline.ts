import { useCallback, useContext, useEffect, useRef, useState } from 'react'
import { AdminError, type Dashboard, type StaffSession, getDashboard, getEvents } from '../admin/api'
import { eventFromUrl, isBusy } from './pipeline'
import { canUsePipeline, StaffAccessContext } from './staffAccessContext'

export type Pipeline = {
  hashtag: string
  data: Dashboard | null
  error: string
  refresh: () => void
}

type Latest = { session: StaffSession | null; hashtag: string; data: Dashboard | null; error: string }

// Store only a navigation hint. Staff data is kept in memory per active session.
const keyFor = (session: StaffSession) => 'settosocial.staff-event:' + session.email.toLowerCase()
const dashboards = new WeakMap<StaffSession, { hashtag: string; data: Dashboard }>()

function rememberedEvent(session: StaffSession) {
  try {
    const value = sessionStorage.getItem(keyFor(session)) ?? ''
    return /^#?[a-zA-Z0-9_-]+$/.test(value) ? value : ''
  } catch { return '' }
}

function rememberEvent(session: StaffSession, hashtag: string) {
  try {
    if (hashtag) sessionStorage.setItem(keyFor(session), hashtag)
    else sessionStorage.removeItem(keyFor(session))
  } catch { /* Storage is optional. */ }
}

function pinEvent(hashtag: string) {
  const url = new URL(window.location.href)
  url.searchParams.set('event', hashtag)
  window.history.replaceState(window.history.state, '', url)
}

/** Reuse the last dashboard between Staff tabs; always refresh it against FastAPI. */
export function usePipeline(): Pipeline {
  const access = useContext(StaffAccessContext)
  const session = access.kind === 'signed-in' && canUsePipeline(access) ? access.session : null
  const [latest, setLatest] = useState<Latest>({ session: null, hashtag: '', data: null, error: '' })
  const [ignored, setIgnored] = useState<{ session: StaffSession; hashtag: string } | null>(null)
  const remembered = session ? rememberedEvent(session) : ''
  const hashtag = eventFromUrl() || (ignored?.session === session && ignored?.hashtag === remembered ? '' : remembered)
  const askNow = useRef<(() => void) | null>(null)

  useEffect(() => {
    if (!session) return
    let cancelled = false
    let timer: number | undefined
    let pending: AbortController | undefined

    const poll = () => {
      window.clearTimeout(timer)
      pending?.abort()
      const controller = new AbortController()
      pending = controller
      const answer = hashtag ? getDashboard(hashtag, controller.signal) : getEvents(controller.signal)
      void answer.then(next => {
        if (cancelled || controller.signal.aborted) return
        if (Array.isArray(next)) {
          if (!next.length) throw new Error('There are no events yet.')
          const picked = next[0].hashtag
          pinEvent(picked)
          setLatest({ session, hashtag: picked, data: null, error: '' })
          return
        }
        if (!eventFromUrl()) pinEvent(hashtag)
        rememberEvent(session, hashtag)
        dashboards.set(session, { hashtag, data: next })
        setLatest({ session, hashtag, data: next, error: '' })
        timer = window.setTimeout(poll, isBusy(next) ? 2000 : 5000)
      }).catch((e: unknown) => {
        if (cancelled || controller.signal.aborted) return
        const status = e instanceof AdminError ? e.status : 0
        if (status === 404 && hashtag && !eventFromUrl()) {
          dashboards.delete(session)
          rememberEvent(session, '')
          setIgnored({ session, hashtag })
          setLatest({ session, hashtag: '', data: null, error: '' })
          return
        }
        const forbidden = status === 401 || status === 403 || status === 404
        const cached = dashboards.get(session)
        if (forbidden) dashboards.delete(session)
        const error = e instanceof Error ? e.message : 'Something went wrong.'
        setLatest({ session, hashtag, data: !forbidden && cached?.hashtag === hashtag ? cached.data : null, error })
        timer = window.setTimeout(poll, 5000)
      })
    }
    askNow.current = poll
    poll()
    return () => {
      cancelled = true
      pending?.abort()
      askNow.current = null
      window.clearTimeout(timer)
    }
  }, [hashtag, session])

  const refresh = useCallback(() => askNow.current?.(), [])
  const current = session !== null && latest.session === session && latest.hashtag === hashtag
  const fallback = session && dashboards.get(session)
  return {
    hashtag,
    data: current ? latest.data : fallback && fallback.hashtag === hashtag ? fallback.data : null,
    error: current ? latest.error : '',
    refresh,
  }
}
