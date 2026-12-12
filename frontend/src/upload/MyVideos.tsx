import { useCallback, useEffect, useState } from 'react'
import type { User } from '@firebase/auth'
import { Pill, PillLink } from '../ui/Pill'
import { UploadEmail } from './UploadEmail'
import './UploadPage.css'

type Clip = {
  id: string
  name: string
  status: string
  event: string
  video_url: string | null
}

type Listing = {
  clips: Clip[]
  next_offset: number | null
}

const ignoreInvite = () => {}

function statusLabel(status: string) {
  if (status === 'uploading') return 'Upload incomplete'
  if (status === 'failed') return 'Upload failed'
  if (status === 'compressing') return 'Processing'
  return 'Uploaded'
}

export default function MyVideos() {
  const [user, setUser] = useState<User | null>(null)
  const [offset, setOffset] = useState(0)
  const [refresh, setRefresh] = useState(0)
  const [list, setList] = useState<(Listing & { uid: string }) | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const visible = list?.uid === user?.uid ? list : null

  useEffect(() => {
    if (!user) return
    const controller = new AbortController()
    async function load(account: User) {
      setBusy(true)
      setError('')
      try {
        const token = await account.getIdToken()
        if (controller.signal.aborted) return
        const res = await fetch('/api/events/me/clips?offset=' + offset, {
          headers: { Authorization: 'Bearer ' + token },
          signal: controller.signal,
          cache: 'no-store',
        })
        if (!res.ok) throw new Error('Could not load videos')
        const page = await res.json() as Listing
        if (!controller.signal.aborted) setList(previous => ({
          uid: account.uid,
          clips: offset && previous?.uid === account.uid
            ? Array.from(new Map([...previous.clips, ...page.clips].map(clip => [clip.id, clip])).values())
            : page.clips,
          next_offset: page.next_offset,
        }))
      } catch {
        if (!controller.signal.aborted) setError('Could not load your videos. Refresh the list or sign in again.')
      } finally {
        if (!controller.signal.aborted) setBusy(false)
      }
    }
    void load(user)
    return () => controller.abort()
  }, [user, offset, refresh])

  const changeUser = useCallback((account: User | null) => {
    setUser(account)
    setList(null)
    setOffset(0)
    setBusy(Boolean(account))
    setError('')
    setRefresh(value => value + 1)
  }, [])

  return (
    <main className="upload page">
      <header className="upload-header">
        <div className="upload-header-copy">
          <h1 className="display">My videos</h1>
          <p>Watch the clips you sent with this account. Only you and authorized event staff can access your submissions here.</p>
        </div>
      </header>
      <section className="upload-card">
        <UploadEmail user={user} onUser={changeUser} invite={null} onInvite={ignoreInvite} locked={busy} />
        {user && <>
          {error && <p className="upload-error" role="alert">{error}</p>}
          {busy && <p role="status">Loading your videos…</p>}
          {visible?.clips.length === 0 && !busy && <p>No videos uploaded with this account yet.</p>}
          {visible && <ul className="my-videos-list">
            {visible.clips.map(clip => <li className="upload-item" key={clip.id}>
              <h2>{clip.name}</h2>
              <p className="upload-muted">{clip.event} · {statusLabel(clip.status)}</p>
              {clip.video_url && <video src={clip.video_url} controls playsInline preload="none" aria-label={clip.name} />}
            </li>)}
          </ul>}
          <div className="upload-email-actions">
            {visible?.next_offset != null && <Pill disabled={busy} onClick={() => setOffset(visible.next_offset!)}>Load more</Pill>}
            <Pill variant="ghost" disabled={busy} onClick={() => {
              setList(null)
              setOffset(0)
              setRefresh(value => value + 1)
            }}>Refresh videos</Pill>
            <PillLink variant="ghost" to="/e/FestivalMainStage">Upload clips</PillLink>
          </div>
        </>}
      </section>
    </main>
  )
}
