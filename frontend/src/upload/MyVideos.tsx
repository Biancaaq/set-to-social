import { useContext, useEffect, useState } from 'react'
import { onIdTokenChanged, type User } from '@firebase/auth'
import { auth } from '../firebase'
import { localDev } from '../localDev'
import { canUsePipeline, StaffAccessContext } from '../staff/staffAccessContext'
import { Pill, PillLink } from '../ui/Pill'
import { UploadEmail } from './UploadEmail'
import './UploadPage.css'

type Clip = {
  id: string
  name: string
  status: string
  event: string
  event_hashtag?: string
  uploader?: string | null
  video_url: string | null
}
type Listing = { clips: Clip[]; next_offset: number | null }
type Scope = 'mine' | 'all'
const ignoreInvite = () => {}

function statusLabel(status: string) {
  if (status === 'uploading') return 'Upload incomplete'
  if (status === 'failed') return 'Upload failed'
  if (status === 'compressing') return 'Processing'
  return 'Uploaded'
}

export default function MyVideos() {
  const access = useContext(StaffAccessContext)
  const isStaff = canUsePipeline(access)
  const [scope, setScope] = useState<Scope>(() =>
    localDev || new URLSearchParams(location.search).get('view') === 'all' ? 'all' : 'mine',
  )
  const [fan, setFan] = useState<User | null>(null)
  const [organizer, setOrganizer] = useState<User | null>(null)
  const personal = fan ?? organizer
  const showingAll = scope === 'all' && isStaff
  const staffEmail = access.kind === 'signed-in' ? access.session.email : ''

  useEffect(() => {
    if (!auth) return
    return onIdTokenChanged(auth, account => {
      setOrganizer(account?.emailVerified && account.email ? account : null)
    }, () => setOrganizer(null))
  }, [])

  return (
    <main className="upload page video-library">
      <header className="upload-header">
        <div className="upload-header-copy">
          <p className="eyebrow">{showingAll ? 'Staff · Video library' : 'Video library'}</p>
          <h1 className="display">{showingAll ? 'All uploads' : 'My videos'}</h1>
          <p>{showingAll
            ? 'Review clips from every event, or open a clip’s event in the staff pipeline.'
            : 'Watch the clips you sent with this account. Only you and authorized staff can access your submissions here.'}</p>
        </div>
      </header>
      <section className="upload-card">
        {isStaff && !localDev && <div className="video-library-controls" role="group" aria-label="Video library view">
          <Pill size="sm" variant={showingAll ? 'ghost' : 'primary'} aria-pressed={!showingAll} onClick={() => setScope('mine')}>My videos</Pill>
          <Pill size="sm" variant={showingAll ? 'primary' : 'ghost'} aria-pressed={showingAll} onClick={() => setScope('all')}>All uploads</Pill>
        </div>}
        {showingAll ? <>
          <p className="upload-muted">Staff session: {staffEmail}</p>
          <VideoCollection key={'all:' + staffEmail} scope="all" account={null} />
        </> : localDev ? (
          <p role="status">{access.kind === 'loading' ? 'Checking the local staff session.' : 'The library needs the local staff demo server.'}</p>
        ) : <>
          {scope === 'all' && access.kind !== 'loading' && <p className="upload-auth-note">
            All uploads requires an admin or owner session. <PillLink to="/staff" size="sm" variant="ghost">Staff sign-in</PillLink>
          </p>}
          {fan || !organizer
            ? <UploadEmail user={fan} onUser={setFan} invite={null} onInvite={ignoreInvite} locked={false} />
            : <p className="video-library-owner" role="status">Signed in as <strong>{organizer.email}</strong>.</p>}
          {personal && <VideoCollection key={'mine:' + personal.uid} scope="mine" account={personal} />}
        </>}
      </section>
    </main>
  )
}

function VideoCollection({ scope, account }: { scope: Scope; account: User | null }) {
  const [offset, setOffset] = useState(0)
  const [refresh, setRefresh] = useState(0)
  const [list, setList] = useState<Listing | null>(null)
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState('')
  const staff = scope === 'all'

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
