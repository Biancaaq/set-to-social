import type { ReactNode } from 'react'

export type WrappedCard = { bg: string; ink: string; body: ReactNode; label: string }
export type ArtistRank = { name: string; value: number }
export type TrackRank = { name: string; artist: string; value: number }
export type SharedFavorite = { artist: string; others: number; matched_contributors: number }

export function recordingTime(seconds: number) {
  const count = Math.max(1, Math.round(seconds))
  const minutes = Math.floor(count / 60)
  return minutes ? minutes + 'm ' + count % 60 + 's' : count + 's'
}

export function topArtistsCard(rows: ArtistRank[]): WrappedCard {
  return {
    label: 'Your top artists',
    bg: '#201839',
    ink: '#fff',
    body: <>
      <p className="wr-kicker">Your recordings</p>
      <h2 className="display wr-title">Top {Math.min(rows.length, 5)} artists</h2>
      <ol className="wr-stats" role="list">
        {rows.slice(0, 5).map((row, i) => <li key={row.name}>
          <span className="wr-rank-num" aria-hidden="true">{i + 1}</span>
          <strong>{row.name}</strong>
          <span>{recordingTime(row.value)}</span>
        </li>)}
      </ol>
      <p className="wr-micro">Ranked by time in your matched clips, not time spent listening.</p>
    </>,
  }
}

export function sharedFavoriteCard(favorite: SharedFavorite): WrappedCard {
  return {
    label: 'Same favorite',
    bg: 'var(--green)',
    ink: '#000',
    body: <>
      <p className="wr-kicker">Same favorite</p>
      <p className="display wr-hero-stat">{favorite.others.toLocaleString()}</p>
      <h2 className="display wr-title">{favorite.others === 1 ? 'Other fan' : 'Other fans'}</h2>
      <p className="wr-text">Also had <strong>{favorite.artist}</strong> as their most recorded artist.</p>
      <p className="wr-micro">Among {favorite.matched_contributors.toLocaleString()} contributors with eligible matches.</p>
    </>,
  }
}

export function topTracksCard(rows: TrackRank[], sample = false): WrappedCard {
  return {
    label: 'Tracks in your clips',
    bg: 'var(--yellow)',
    ink: '#000',
    body: <>
      <p className="wr-kicker">On repeat</p>
      <h2 className="display wr-title">Tracks in your clips</h2>
      <ol className="wr-stats" role="list">
        {rows.slice(0, 4).map((row, i) => <li key={JSON.stringify([row.artist, row.name])}>
          <span className="wr-rank-num" aria-hidden="true">{i + 1}</span>
          <span className="wr-track"><strong>{row.name}</strong><small>{row.artist}</small></span>
          <span>{recordingTime(row.value)}</span>
        </li>)}
      </ol>
      {sample && <p className="wr-micro">Real releases by lineup artists, not a verified festival setlist.</p>}
    </>,
  }
}
