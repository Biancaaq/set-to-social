import { useContext, useEffect, useState } from 'react'
import { localDev } from '../localDev'
import { getDemoAudience, lineupSource, type AnalyticsMetric, type AnalyticsRank } from '../audience/demoAudience'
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
  genre_options: { id: string; name: string }[]
  genres: AnalyticsRank[]
  artists: AnalyticsRank[]
  tracks: AnalyticsRank[]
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

const minute = new Intl.NumberFormat('en', { minimumFractionDigits: 1, maximumFractionDigits: 1 })
const minutes = (seconds: number) => seconds > 0 && seconds < 3 ? '<0.1' : minute.format(seconds / 60)
type Selection = { genre: string; metric: AnalyticsMetric }
const INITIAL: Selection = { genre: '', metric: 'contributors' }

function Filters({ value, options, onChange }: {
  value: Selection
  options: Audience['genre_options']
  onChange: (selection: Selection) => void
}) {
  return (
    <div className="card audience-filters">
      <label>Music genre
        <select value={value.genre} onChange={event => onChange({ ...value, genre: event.target.value })}>
          <option value="">All genres</option>
          {options.map(genre => <option value={genre.id} key={genre.id}>{genre.name}</option>)}
        </select>
      </label>
      <label>Rank by
        <select value={value.metric} onChange={event => {
          const metric = event.target.value
          if (metric === 'contributors' || metric === 'clips' || metric === 'time') onChange({ ...value, metric })
        }}>
          <option value="contributors">Unique contributors</option>
          <option value="clips">Contributed clips</option>
          <option value="time">Recorded minutes</option>
        </select>
      </label>
    </div>
  )
}

function Ranking({ title, rows, measure, sort, empty }: {
  title: string; rows: AnalyticsRank[]; measure: string; sort: AnalyticsMetric; empty: string
}) {
  const field = sort === 'time' ? 'seconds' : sort === 'clips' ? 'clips' : 'value'
  const max = Math.max(1, ...rows.map(row => row[field]))
  return (
    <section className="card audience-panel audience-rank-panel">
      <h2>{title}</h2>
      <p className="muted">{measure}</p>
      {rows.length ? <table className="audience-table" aria-label={title}>
        <thead><tr>
          <th scope="col">Name</th>
          <th scope="col" aria-sort={sort === 'contributors' ? 'descending' : undefined}>People</th>
          <th scope="col" aria-sort={sort === 'clips' ? 'descending' : undefined}>Clips</th>
          <th scope="col" aria-sort={sort === 'time' ? 'descending' : undefined}>Min.</th>
        </tr></thead>
        <tbody>
          {rows.map(row => <tr key={(row.artist ?? '') + ':' + row.name}>
            <th scope="row">{row.name}{row.artist && <small>{row.artist}</small>}
              <span className="audience-track" aria-hidden="true"><span style={{ width: (100 * row[field] / max) + '%' }} /></span>
            </th>
            <td>{number.format(row.value)}</td>
            <td>{number.format(row.clips)}</td>
            <td>{minutes(row.seconds)}</td>
          </tr>)}
        </tbody>
      </table> : <p>{empty}</p>}
    </section>
  )
}

function Board({ data, demo, selection, onChange, pending, failed }: {
  data: Audience; demo: boolean; selection: Selection; onChange: (value: Selection) => void; pending?: boolean; failed?: boolean
}) {
  const empty = 'No publishable matches for this breakdown yet.'
  return (
    <>
      <div className="audience-context">
        <strong>{data.event}</strong>
        {demo && <span className="staff-local-badge">Simulated data</span>}
        <p className="muted">{demo
          ? <>240 fictional profiles. <a href={lineupSource} target="_blank" rel="noreferrer">Real 2026 lineup artists</a>; recordings and attendance are simulated.</>
          : <>Based on recordings contributors agreed to include in Wrapped, not listening history or verified attendance. Groups under {data.minimum_group} people are hidden.</>}</p>
      </div>
      <dl className="audience-kpis" aria-label="Whole event">
        {([
          ['Wrapped contributors', data.contributors],
          ['Contributors with a match', data.match_contributors],
          ['Clips with a match', data.matched_clips],
        ] as const).map(([label, value]) => (
          <div className="card" key={label}><dt>{label}</dt><dd>{metric(value)}</dd></div>
        ))}
      </dl>
      <Filters value={selection} options={data.genre_options} onChange={onChange} />
      <p className="muted">Filters apply to the three rankings. Minutes count identified footage across clips; clips and matches can belong to more than one genre.</p>
      <div className="audience-grid" aria-busy={pending}>
        {failed ? null : pending ? <p role="status">Updating rankings.</p> : <>
          <Ranking title="Music genres" rows={data.genres} measure="People, contributed clips and identified minutes by genre" sort={selection.metric} empty={empty} />
          <Ranking title="Top recorded artists" rows={data.artists} measure="People, contributed clips and identified minutes by artist" sort={selection.metric} empty={empty} />
          <Ranking title="Top matched tracks" rows={data.tracks} measure="People, contributed clips and identified minutes by track" sort={selection.metric} empty={empty} />
        </>}
        <Chart title="Age bands" rows={data.age_bands} measure="Whole event · contributors who chose to share a range" empty={empty} />
        <section className="card audience-panel audience-promo">
          <h2>Campaign audience</h2>
          <p className="muted">Whole-event estimate. This dashboard does not send emails or show recipient lists.</p>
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

function DemoBoard() {
  const [selection, setSelection] = useState(INITIAL)
  return <Board data={getDemoAudience(selection.genre, selection.metric)} demo selection={selection} onChange={setSelection} />
}
function LiveBoard() {
  const [events, setEvents] = useState<EventName[]>([])
  const [selection, setSelection] = useState(INITIAL)
  const [data, setData] = useState<{ key: string; result: Audience } | null>(null)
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
  const query = new URLSearchParams({ view: 'analytics', metric: selection.metric })
  if (selection.genre) query.set('genre', selection.genre)
  const key = query.toString()
  useEffect(() => {
    if (!wanted) return
    const controller = new AbortController()
    void (async () => {
      try {
        const res = await fetch('/api/admin/events/' + encodeURIComponent(wanted) + '?' + key, {
          credentials: 'same-origin', cache: 'no-store', signal: controller.signal,
        })
        if (!res.ok) throw new Error('Could not load analytics for this event.')
        const next = await res.json() as Audience
        if (!controller.signal.aborted) {
          setData({ key, result: next })
          setError('')
        }
      } catch {
        if (!controller.signal.aborted) setError('Could not load analytics for this event.')
      }
    })()
    return () => controller.abort()
  }, [wanted, key])
  return (
    <>
      {events.length > 0 && <label className="audience-picker">
        <span>Event</span>
        <select value={wanted} onChange={(e) => window.location.assign(withEvent('/staff/analytics', e.target.value))}>
          {wanted && !events.some(e => e.hashtag === wanted) && <option value={wanted}>{wanted}</option>}
          {events.map(e => <option key={e.hashtag} value={e.hashtag}>{e.name}</option>)}
        </select>
      </label>}
      {error && <p role="alert">{error}</p>}
      {data ? <Board data={data.result} demo={false} selection={selection} onChange={next => { setError(''); setSelection(next) }} pending={data.key !== key && !error} failed={!!error} /> : (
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
      ) : localDev ? <DemoBoard /> : (
        <LiveBoard key={access.kind === 'signed-in' ? access.session.email : ''} />
      )}
    </StaffShell>
  )
}
