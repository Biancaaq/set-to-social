import { useCallback, useEffect, useState } from 'react'
import { UPLOAD_EVENT } from '../eventLink'
import {
  addSong,
  buildLineup,
  deleteSong,
  getOverview,
  saveSong,
  setPublished,
  type ReplayOverview,
  type StaffSong,
} from '../replay/adminApi'
import { clock } from '../replay/logic'
import { Link } from '../ui/router'
import { StaffShell } from './StaffShell'
import '../replay/replay.css'

/** Staff: make the lineup of artists and songs, correct it, and publish the replay. */
export default function StaffReplay() {
  const hashtag = new URLSearchParams(window.location.search).get('event') || UPLOAD_EVENT
  const [view, setView] = useState<ReplayOverview | null>(null)
  const [error, setError] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    try {
      setView(await getOverview(hashtag))
      setError(null)
    } catch (e) {
      setError((e as Error).message)
    }
  }, [hashtag])

  useEffect(() => {
    void refresh()
  }, [refresh])
  // While the lineup is being made, follow it.
  const running = view?.job.running
  useEffect(() => {
    if (!running) return
    const timer = window.setInterval(() => void refresh(), 1500)
    return () => window.clearInterval(timer)
  }, [running, refresh])

  const act = async (work: () => Promise<void>) => {
    try {
      await work()
      await refresh()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  return (
    <StaffShell
      title="Replay"
      intro="Turn the synced footage into a concert replay: who plays what, and from which phones. Fans see it once you publish."
      demo={false}
    >
      <div className="rp-admin">
        {error && <p className="rp-error">{error}</p>}
        {view && (
          <>
            <div className="rp-admin-bar">
              <button
                type="button"
                className="rp-btn rp-btn-hot"
                disabled={!view.has_sync || view.job.running}
                onClick={() => act(() => buildLineup(hashtag))}
              >
                {view.job.running ? `Making the lineup… ${view.job.done}/${view.job.total}` : 'Make the lineup'}
              </button>
              <button
                type="button"
                className="rp-btn"
                onClick={() => act(() => setPublished(hashtag, !view.published))}
              >
                {view.published ? 'Unpublish the replay' : 'Publish the replay'}
              </button>
              {view.published && (
                <Link className="rp-btn" to={`/events/${encodeURIComponent(hashtag)}`}>
                  Open the replay
                </Link>
              )}
            </div>
            {!view.has_sync && <p className="rp-dim">Run sync first (the Sync tab): the replay is built from its result.</p>}
            {!view.can_recognize && (
              <p className="rp-dim">
                Songs are not named automatically: no recognition service is set up on the server
                (SETTOSOCIAL_ACRCLOUD_*). Name them below.
              </p>
            )}
            {view.job.error && <p className="rp-error">{view.job.error}</p>}
            {view.published && (
              <p className="rp-dim">
                This replay is public: anyone with the link can watch the clips of everyone who filmed this night.
                Withdrawn clips drop out of it straight away.
              </p>
            )}
            {view.groups.map((g) => (
              <GroupEditor
                key={g.id}
                group={g}
                songs={view.segments.filter((s) => s.group === g.id)}
                hashtag={hashtag}
                act={act}
              />
            ))}
          </>
        )}
      </div>
    </StaffShell>
  )
}

type Group = { id: number; duration: number; cameras: number }

function GroupEditor({
  group,
  songs,
  hashtag,
  act,
}: {
  group: Group
  songs: StaffSong[]
  hashtag: string
  act: (work: () => Promise<void>) => Promise<void>
}) {
  return (
    <section className="rp-group">
      <h2 className="rp-h">
        Footage {group.id + 1} · {group.cameras} camera{group.cameras === 1 ? '' : 's'} · {clock(group.duration)}
      </h2>
      {songs.map((s) => (
        <SongRow key={`${s.id}-${s.source}-${s.start}-${s.end}-${s.artist}-${s.title}`} song={s} act={act} />
      ))}
      <button
        type="button"
        className="rp-btn"
        onClick={() =>
          act(() => addSong(hashtag, { group: group.id, start: 0, end: group.duration, artist: '', title: '' }))
        }
      >
        Add a song
      </button>
    </section>
  )
}

function SongRow({ song, act }: { song: StaffSong; act: (work: () => Promise<void>) => Promise<void> }) {
  const [artist, setArtist] = useState(song.artist ?? '')
  const [title, setTitle] = useState(song.title ?? '')
  const [start, setStart] = useState(String(Math.round(song.start)))
  const [end, setEnd] = useState(String(Math.round(song.end)))
  const body = { group: song.group, start: Number(start), end: Number(end), artist, title }
  const valid = Number.isFinite(body.start) && Number.isFinite(body.end) && body.end > body.start && body.start >= 0
  return (
    <div className="rp-row">
      <input className="rp-field" aria-label="Artist" placeholder="Artist" value={artist} onChange={(e) => setArtist(e.target.value)} />
      <input className="rp-field" aria-label="Song" placeholder="Song" value={title} onChange={(e) => setTitle(e.target.value)} />
      <input className="rp-field rp-num" aria-label="Starts at (seconds)" inputMode="numeric" value={start} onChange={(e) => setStart(e.target.value)} />
      <input className="rp-field rp-num" aria-label="Ends at (seconds)" inputMode="numeric" value={end} onChange={(e) => setEnd(e.target.value)} />
      <span className="rp-dim rp-source">{song.source === 'recognized' ? 'recognised' : song.source === 'staff' ? 'by staff' : 'unnamed'}</span>
      <button type="button" className="rp-btn" disabled={!valid} onClick={() => act(() => saveSong(song.id, body))}>
        Save
      </button>
      <button type="button" className="rp-btn" onClick={() => act(() => deleteSong(song.id))}>
        Delete
      </button>
    </div>
  )
}
