import { useEffect, useState } from 'react'
import { Link } from '../ui/router'
import { listConcerts, type ConcertCard } from './api'
import { clock } from './logic'
import { parisCard } from './paris'
import './replay.css'

/** The Events tab: every concert whose footage staff has published as a replay. */
export default function ReplayList() {
  const [shows, setShows] = useState<ConcertCard[] | null>(null)
  const [offline, setOffline] = useState(false)

  useEffect(() => {
    let cancelled = false
    listConcerts()
      .then((s) => !cancelled && setShows(s))
      .catch(() => !cancelled && setOffline(true))
    return () => {
      cancelled = true
    }
  }, [])

  return (
    <main className="page wrap rp-page">
      <p className="eyebrow">Events</p>
      <h1 className="display display-xl">Relive the night</h1>
      <p className="lede">
        Every concert, filmed by the people in the crowd. Pick one, jump to any artist or song, and switch to another
        phone without losing your place.
      </p>
      {offline && <p className="rp-dim">Only the built-in Paris replay is available offline.</p>}
      {!offline && shows === null && <p className="rp-dim">Loading more events…</p>}
      {shows?.length === 0 && <p className="rp-dim">More concerts coming soon.</p>}
      <ul className="rp-cards">
        {[parisCard, ...(shows ?? []).filter(show => show.hashtag !== parisCard.hashtag)].map((show) => (
          <li key={show.hashtag}>
            <Link to={`/events/${encodeURIComponent(show.hashtag)}`} className="rp-card">
              <span className="rp-card-name">{show.name}</span>
              <span className="rp-dim">{show.artists.length > 0 ? show.artists.join(' · ') : 'Lineup coming soon'}</span>
              <span className="rp-card-facts">
                {show.songs} songs · {show.cameras} cameras · {clock(show.duration)} of footage
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </main>
  )
}
