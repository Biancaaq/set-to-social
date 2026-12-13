import { useContext, useEffect, useState } from 'react'
import { localDev } from '../localDev'
import { demoAudienceSummary, lineupSource } from '../audience/demoAudience'
import { getEvents, type EventName } from '../admin/api'
import { eventFromUrl, withEvent } from './pipeline'
import { StaffShell } from './StaffShell'
import { StaffAccessContext, canUsePipeline } from './staffAccessContext'
import './audience.css'

type Rank = { name: string; value: number; artist?: string }
type Audience = {
  event: string
  contributors: number | null
  matched_clips: number | null
  match_contributors: number | null
  artists: Rank[]
  tracks: Rank[]
  age_bands: Rank[]
  promotion: { opted_in: number | null; romanian_artist_interest: number | null }
  minimum_group: number
}

const number = new Intl.NumberFormat('en')
const metric = (n: number | null) => n === null ? '—' : number.format(n)

function Chart({ title, rows, measure, empty }: { title: string; rows: Rank[]; measure: string; empty: string }) {
  const max = Math.max(1, ...rows.map(row => row.value))
  return (
    <section className="card audience-panel">
      <h2>{title}</h2>
      <p className="muted">{measure}</p>
      {rows.length ? (
        <ol className="audience-rank">
          {rows.map(({ name, value, artist }) => (
            <li key={(artist ?? '') + ':' + name}>
              <span>{name}{artist && <small>{artist}</small>}</span>
              <strong>{number.format(value)}</strong>
              <span className="audience-track" aria-hidden="true"><span style={{ width: (100 * value / max) + '%' }} /></span>
            </li>
          ))}
        </ol>
      ) : <p>{empty}</p>}
    </section>
  )
}

function Board({ data, demo }: { data: Audience; demo: boolean }) {
  const empty = 'Not enough contributors to show this breakdown yet.'
  return (
    <>
      <div className="audience-context">
        <strong>{data.event}</strong>
        {demo && <span className="staff-local-badge">Simulated data</span>}
        <p className="muted">{demo
          ? <>240 fictional profiles. <a href={lineupSource} target="_blank" rel="noreferrer">Real 2026 lineup artists</a>; recordings and attendance are simulated.</>
          : <>Based on recordings contributors agreed to include in Wrapped, not listening history or verified attendance. Groups under {data.minimum_group} people are hidden.</>}</p>
      </div>
      <dl className="audience-kpis">
        {[
          ['Wrapped contributors', data.contributors],
          ['Contributors with a match', data.match_contributors],
          ['Clips with a match', data.matched_clips],
        ].map(([label, value]) => (
          <div className="card" key={label}><dt>{label}</dt><dd>{metric(value as number | null)}</dd></div>
        ))}
      </dl>
      <div className="audience-grid">
        <Chart title="Top recorded artists" rows={data.artists} measure="Unique contributors with a matched clip" empty={empty} />
        <Chart title="Top matched tracks" rows={data.tracks} measure="Unique contributors with a matched clip" empty={empty} />
        <Chart title="Age bands" rows={data.age_bands} measure="Contributors who chose to share an age range" empty={empty} />
        <section className="card audience-panel audience-promo">
          <h2>Campaign audience</h2>
          <p className="muted">Aggregated preview. This dashboard does not send emails or show recipient lists.</p>
          <dl>
            <div><dt>Opted into personalized promotions</dt><dd>{metric(data.promotion.opted_in)}</dd></div>
            <div><dt>Opted in, mostly Romanian lineup recordings</dt><dd>{metric(data.promotion.romanian_artist_interest)}</dd></div>
          </dl>
          <p className="muted">The second group is based on a curated artist list and identified recording time, not verified attendance.</p>
        </section>
      </div>
    </>
  )
}

function LiveBoard() {
  const [events, setEvents] = useState<EventName[]>([])
  const [data, setData] = useState<Audience | null>(null)
  const [error, setError] = useState('')
  const hashtag = eventFromUrl()
  useEffect(() => {
    const controller = new AbortController()
    void getEvents(controller.signal).then(result => {
      if (!controller.signal.aborted) setEvents(result)
    }).catch(() => {
      if (!hashtag && !controller.signal.aborted) setError('Could not load events.')
    })
    return () => controller.abort()
  }, [hashtag])
  const wanted = hashtag || events[0]?.hashtag
  useEffect(() => {
    if (!wanted) return
    const controller = new AbortController()
    void (async () => {
      try {
        const res = await fetch('/api/admin/events/' + encodeURIComponent(wanted) + '?view=analytics', {
          credentials: 'same-origin', cache: 'no-store', signal: controller.signal,
        })
        if (!res.ok) throw new Error('Could not load analytics for this event.')
        const next = await res.json() as Audience
        if (!controller.signal.aborted) setData(next)
      } catch {
        if (!controller.signal.aborted) setError('Could not load analytics for this event.')
      }
    })()
    return () => controller.abort()
  }, [wanted])
  return (
    <>
      {events.length > 0 && <label className="audience-picker">
        <span>Event</span>
        <select value={wanted} onChange={(e) => window.location.assign(withEvent('/staff/analytics', e.target.value))}>
          {wanted && !events.some(e => e.hashtag === wanted) && <option value={wanted}>{wanted}</option>}
          {events.map(e => <option key={e.hashtag} value={e.hashtag}>{e.name}</option>)}
        </select>
      </label>}
      {error ? <p role="alert">{error}</p> : data ? <Board data={data} demo={false} /> : (
        <p role="status">{wanted ? 'Loading audience analytics.' : 'Waiting for an event with uploads.'}</p>
      )}
    </>
  )
}
export default function AudienceAnalytics() {
  const access = useContext(StaffAccessContext)
  return (
    <StaffShell title="Audience analytics" intro="See what people recorded, and preview the audience for a future show.">
      {access.kind === 'loading' ? <p role="status">Checking staff access.</p> : !canUsePipeline(access) ? (
        <p>Sign in as a staff admin or owner to view audience analytics.</p>
      ) : localDev ? <Board data={demoAudienceSummary} demo /> : (
        <LiveBoard key={access.kind === 'signed-in' ? access.session.email : ''} />
      )}
    </StaffShell>
  )
}
