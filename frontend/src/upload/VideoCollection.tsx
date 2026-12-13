import { useEffect, useState } from 'react'
import type { User } from '@firebase/auth'
import { Pill, PillLink } from '../ui/Pill'

type Clip = {
  id: string
  name: string
  status: string
  event: string
  event_hashtag?: string
  wrapped_enabled?: boolean
  uploader?: string | null
  video_url: string | null
}
type Listing = { clips: Clip[]; next_offset: number | null }
type Scope = 'mine' | 'all'
function statusLabel(status: string) {
  if (status === 'uploading') return 'Upload incomplete'
  if (status === 'failed') return 'Upload failed'
  if (status === 'uploaded' || status === 'compressing') return 'Processing'
  return 'Uploaded'
}

export function VideoCollection({ scope, account }: { scope: Scope; account: User | null }) {
  const [offset, setOffset] = useState(0)
  const [refresh, setRefresh] = useState(0)
  const [list, setList] = useState<Listing | null>(null)
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState('')
  const staff = scope === 'all'
  const wrappedEvents = new Map(list?.clips.filter(clip => clip.wrapped_enabled && clip.event_hashtag)
    .map(clip => [clip.event_hashtag!, clip.event]))

  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      setBusy(true)
      setError('')
      try {
        const token = account ? await account.getIdToken() : null
        if (controller.signal.aborted) return
        const url = staff ? '/api/admin/events?view=uploads&offset=' : '/api/events/me/clips?offset='
        const res = await fetch(url + offset, {
          headers: token ? { Authorization: 'Bearer ' + token } : undefined,
          signal: controller.signal,
          cache: 'no-store',
        })
        if (!res.ok) {
          if (!controller.signal.aborted && (res.status === 401 || res.status === 403)) setList(null)
          throw new Error('Could not load videos')
        }
        const page = await res.json() as Listing
        if (!controller.signal.aborted) setList(previous => ({
          clips: offset && previous
            ? Array.from(new Map([...previous.clips, ...page.clips].map(clip => [clip.id, clip])).values())
            : page.clips,
          next_offset: page.next_offset,
        }))
      } catch {
        if (!controller.signal.aborted) setError('Could not load the videos. Refresh the list or sign in again.')
      } finally {
        if (!controller.signal.aborted) setBusy(false)
      }
    }
    void load()
    return () => controller.abort()
  }, [staff, account, offset, refresh])

  return <>
    {error && <p className="upload-error" role="alert">{error}</p>}
    {busy && <p role="status">Loading videos.</p>}
    {list?.clips.length === 0 && !busy && <p>{staff ? 'No clips have been submitted yet.' : 'No videos uploaded with this account yet.'}</p>}
    {!staff && wrappedEvents.size > 0 && <section className="video-wrapped-panel" aria-labelledby="video-wrapped-title">
      <div>
        <h2 id="video-wrapped-title">Your Wrapped</h2>
        <p className="upload-muted">Choose an event to see your personal recap.</p>
      </div>
      <div className="video-library-controls">
        {Array.from(wrappedEvents, ([hashtag, event]) =>
          <PillLink key={hashtag} to={`/w/${encodeURIComponent(hashtag)}`} size="sm">
            {event} Wrapped
          </PillLink>)}
      </div>
    </section>}
    {!staff && list && list.clips.length > 0 && <h2 className="video-library-heading">Your uploads</h2>}
    {list && list.clips.length > 0 && <ul className="my-videos-list">
      {list.clips.map(clip => <li className="upload-item" key={clip.id}>
        <h2>{clip.name}</h2>
        <p className="upload-muted">{clip.event} · {statusLabel(clip.status)}{staff && clip.uploader ? ` · @${clip.uploader.replace(/^@/, '')}` : ''}</p>
        {clip.video_url && <video src={clip.video_url} controls playsInline preload="none" aria-label={clip.name} />}
        {staff && clip.event_hashtag && <PillLink to={`/staff/footage?event=${encodeURIComponent(clip.event_hashtag)}`} variant="ghost" size="sm">Open event uploads</PillLink>}
      </li>)}
    </ul>}
    <div className="video-library-controls">
      {list?.next_offset != null && <Pill disabled={busy} onClick={() => setOffset(list.next_offset!)}>Load more</Pill>}
      <Pill variant="ghost" disabled={busy} onClick={() => {
        setList(null)
        setOffset(0)
        setRefresh(value => value + 1)
      }}>Refresh videos</Pill>
      <PillLink variant="ghost" to={staff ? '/staff/footage' : '/e/FestivalMainStage'}>{staff ? 'Staff pipeline' : 'Upload more clips'}</PillLink>
    </div>
  </>
}
