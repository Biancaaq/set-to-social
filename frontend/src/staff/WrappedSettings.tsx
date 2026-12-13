import { type FormEvent, useEffect, useState } from 'react'
import { getWrappedSchedule, setWrappedSchedule } from '../admin/api'
import { Pill, PillLink } from '../ui/Pill'
import { StaffGate } from './StaffGate'
import { StaffShell } from './StaffShell'
import { usePipeline } from './usePipeline'

export default function WrappedSettings() {
  const pipeline = usePipeline()
  return (
    <StaffShell
      title="Festival Wrapped"
      intro="Fans get a personal music recap as their videos are recognized. Set the cutoff for the festival-wide highlights."
      pipeline={pipeline}
    >
      <StaffGate pipeline={pipeline}>
        {data => <Schedule key={data.event.hashtag} hashtag={data.event.hashtag} />}
      </StaffGate>
    </StaffShell>
  )
}

type ScheduleStatus = Awaited<ReturnType<typeof getWrappedSchedule>>

function Schedule({ hashtag }: { hashtag: string }) {
  const [endsAt, setEndsAt] = useState('')
  const [timezone, setTimezone] = useState(() => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC')
  const [cutoff, setCutoff] = useState('')
  const [status, setStatus] = useState<ScheduleStatus | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    void getWrappedSchedule(hashtag, controller.signal).then(result => {
      if (!controller.signal.aborted) {
        setStatus(result)
        setError('')
      }
    }).catch((e: unknown) => {
      if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Could not load Wrapped settings.')
    })
    return () => controller.abort()
  }, [hashtag, retry])

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const result = await setWrappedSchedule(hashtag, endsAt, timezone.trim(), cutoff)
      setStatus(current => current && { ...current, cutoff: Date.parse(result.cutoff) / 1000 })
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save the cutoff.')
    } finally {
      setBusy(false)
    }
  }

  const scheduled = status?.cutoff != null
  return (
    <div className="staff-wrapped-grid">
      <section className="card staff-wrapped-recap" aria-labelledby="personal-wrapped">
        <h2 className="display display-m" id="personal-wrapped">Personal recap</h2>
        <p>Fans can see the genres and artists they recorded after their uploads finish recognition.</p>
        {status && <span className={'chip ' + (status.recognition_enabled ? 'chip-violet' : 'chip-coral')}>
          {status.recognition_enabled ? 'On by default' : 'Recognition unavailable'}
        </span>}
        {status && !status.recognition_enabled && <p className="muted">Configure ACRCloud on the backend to start recognizing music.</p>}
        <PillLink to={'/w/' + encodeURIComponent(hashtag)} size="sm" variant="ghost">Open fan recap</PillLink>
      </section>
      <section className="card staff-wrapped-schedule" aria-labelledby="festival-highlights">
        <div className="staff-wrapped-heading">
          <h2 className="display display-m" id="festival-highlights">Festival highlights</h2>
          {status && <span className={'chip ' + (scheduled ? 'chip-violet' : 'chip-muted')}>
            {status.published ? 'Published' : scheduled ? 'Scheduled' : 'Unscheduled'}
          </span>}
        </div>
        {scheduled && <p role="status" className="muted">
          Upload cutoff{' '}
          <time dateTime={new Date(status.cutoff! * 1000).toISOString()}>
            {new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(status.cutoff! * 1000)}
          </time>{' '}in your local time.
        </p>}
        {error && <p role="alert">{error}</p>}
        {!status && (error
          ? <Pill size="sm" onClick={() => { setError(''); setRetry(value => value + 1) }}>Try again</Pill>
          : <p role="status">Loading the schedule…</p>)}
        {status && !status.published && (
          <form className="staff-wrapped-form" onSubmit={save}>
            <label>
              <span>Event ends</span>
              <input type="datetime-local" value={endsAt} onChange={e => setEndsAt(e.target.value)} required />
            </label>
            <label>
              <span>Event time zone</span>
              <input value={timezone} onChange={e => setTimezone(e.target.value)} required placeholder="Europe/Bucharest" />
            </label>
            <label className="staff-wrapped-cutoff">
              <span>Custom upload cutoff</span>
              <input type="datetime-local" value={cutoff} onChange={e => setCutoff(e.target.value)} aria-describedby="wrapped-cutoff-note" />
            </label>
            <p className="muted staff-wrapped-cutoff" id="wrapped-cutoff-note">Leave it blank to close at noon the next day in the event’s time zone.</p>
            <Pill type="submit" variant="violet" disabled={busy}>
              {busy ? 'Saving…' : scheduled ? 'Update cutoff' : 'Schedule highlights'}
            </Pill>
          </form>
        )}
      </section>
    </div>
  )
}
