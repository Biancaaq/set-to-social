import { useEffect, useState } from 'react'
import type { User } from '@firebase/auth'
import { UploadEmail } from '../upload/UploadEmail'
import { PillLink } from '../ui/Pill'
import { WrappedStory } from './WrappedStory'
import { recordingTime, sharedFavoriteCard, topArtistsCard, topTracksCard, type SharedFavorite, type TrackRank, type WrappedCard } from './WrappedCards'
import '../upload/UploadPage.css'

type Rank = { name: string; value: number }
type Rankings = { artists: Rank[]; genres: Rank[] }
type Recap = Rankings & {
  tracks?: TrackRank[]
  shared_favorite?: SharedFavorite | null
  event: string
  enabled: boolean
  clip_count: number
  upload_status?: { incomplete: number; failed: number; older: number }
  pending: number
  matched: number
  failed: number
  festival: (Rankings & { artists_contributors: number; genres_contributors: number }) | null
}

const ignoreInvite = () => {}
const plural = (count: number, noun: string) => count === 1 ? noun : noun + 's'

function rankingCard(label: string, rows: Rank[], contributors?: number) {
  return {
    label,
    bg: contributors === undefined ? '#1c1835' : 'var(--violet)',
    ink: '#fff',
    body: <>
      <h2 className="display wr-title">{label}</h2>
      {contributors !== undefined && <p>Based on matches from {contributors} {plural(contributors, 'contributor')}.</p>}
      <ol className="wr-ranking">
        {rows.map(row => <li key={row.name}>
          <strong>{row.name}</strong>
          <span>{contributors === undefined ? recordingTime(row.value) : row.value + ' ' + plural(row.value, 'contributor')}</span>
        </li>)}
      </ol>
    </>,
  }
}

function PersonalRecap({ data, hashtag }: { data: Recap; hashtag: string }) {
  const cards: WrappedCard[] = [{
    label: 'Your recordings',
    bg: '#1c1835',
    ink: '#fff',
    body: <>
      <p className="wr-kicker">Your recordings</p>
      <h2 className="display wr-title">{data.matched} of {data.clip_count} clips matched</h2>
      {data.pending > 0 && <p role="status">{data.pending} {plural(data.pending, 'clip')} waiting for music recognition.</p>}
      {data.failed > 0 && <p>Music recognition couldn’t finish for {data.failed} {plural(data.failed, 'clip')}.</p>}
      {data.matched === 0 && data.pending === 0 && <p>We couldn’t identify a track in your recordings yet.</p>}
      {data.matched > 0 && !data.genres.length && <p>Genre information is unavailable for your matches.</p>}
      {!data.festival && <p>Festival highlights appear after the event.</p>}
      {data.festival && !data.festival.artists.length && !data.festival.genres.length &&
        <p>Too few contributors had matches to publish festival rankings.</p>}
    </>,
  }]
  if (data.artists.length) cards.push(topArtistsCard(data.artists))
  if (data.shared_favorite) cards.push(sharedFavoriteCard(data.shared_favorite))
  if (data.tracks?.length) cards.push(topTracksCard(data.tracks))
  if (data.genres.length) cards.push(rankingCard('Your top recorded genres', data.genres))
  if (data.festival?.artists.length) cards.push(rankingCard('Festival’s most recorded artists', data.festival.artists, data.festival.artists_contributors))
  if (data.festival?.genres.length) cards.push(rankingCard('Festival’s most recorded genres', data.festival.genres, data.festival.genres_contributors))

  return <WrappedStory cards={cards} title={data.event} subtitle={'#' + hashtag} />
}

export default function LiveWrapped({ hashtag }: { hashtag: string }) {
  const [user, setUser] = useState<User | null>(null)
  const [data, setData] = useState<{ uid: string; recap: Recap } | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!user) return
    const account = user
    const controller = new AbortController()
    let timer: number
    async function refresh() {
      try {
        const token = await account.getIdToken()
        const response = await fetch('/api/events/me/clips?wrapped_event=' + encodeURIComponent(hashtag), {
          headers: { Authorization: 'Bearer ' + token },
          cache: 'no-store',
          signal: controller.signal,
        })
        if (!response.ok) throw new Error('Could not load Wrapped')
        const recap = await response.json() as Recap
        if (!controller.signal.aborted) {
          setData({ uid: account.uid, recap })
          setError('')
        }
      } catch {
        if (!controller.signal.aborted) {
          setData(null)
          setError('Could not load your recap. Trying again shortly.')
        }
      } finally {
        if (!controller.signal.aborted) timer = window.setTimeout(refresh, 15000)
      }
    }
    void refresh()
    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [hashtag, user])

  const recap = user && data?.uid === user.uid ? data.recap : null
  return <>
    <div hidden={!!recap?.enabled && !!recap.clip_count}>
    <main className="upload page video-library">
      <section className="upload-card">
        <h1 className="display">Festival Wrapped</h1>
        <UploadEmail user={user} onUser={setUser} invite={null} onInvite={ignoreInvite} locked={false} />
        {user && error && <p role="alert">{error}</p>}
        {user && !error && !recap && <p role="status">Loading your recap…</p>}
        {recap && !recap.enabled && <p>Wrapped is unavailable for this event.</p>}
        {recap?.enabled && !recap.clip_count && <EmptyRecap uploads={recap.upload_status} />}
        <div className="upload-email-actions">
          <PillLink to={'/e/' + encodeURIComponent(hashtag)} size="sm">Back to event uploads</PillLink>
          {user && <PillLink to="/my-videos" variant="ghost" size="sm">Check My videos</PillLink>}
        </div>
      </section>
    </main>
    </div>
    {recap?.enabled && !!recap.clip_count && <PersonalRecap key={user?.uid + ":" + hashtag} data={recap} hashtag={hashtag} />}
  </>
}

function EmptyRecap({ uploads }: { uploads: Recap['upload_status'] }) {
  if (!uploads) return <p>Your recap will appear when an eligible upload is ready.</p>
  if (!uploads.older && !uploads.failed && !uploads.incomplete) {
    return <p>There are no uploads for this event on this account. The Staff upload count includes all contributors.</p>
  }
  return <ul>
    {uploads.incomplete > 0 && <li>{uploads.incomplete} {plural(uploads.incomplete, 'upload')} still in progress. Resume uploads on the event page.</li>}
    {uploads.failed > 0 && <li>{uploads.failed} {plural(uploads.failed, 'clip')} couldn’t be processed. Check your uploads and try again.</li>}
    {uploads.older > 0 && <li>Wrapped consent is missing for {uploads.older} older {plural(uploads.older, 'clip')}. Upload that footage again and accept the current consent form to include it.</li>}
  </ul>
}
