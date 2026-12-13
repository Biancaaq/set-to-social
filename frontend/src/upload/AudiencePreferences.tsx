import { useEffect, useRef, useState, type FormEvent, type SyntheticEvent } from 'react'
import type { User } from '@firebase/auth'
import { Pill } from '../ui/Pill'

const AGE_BANDS = ['18-24', '25-34', '35-44', '45-54', '55-64', '65+'] as const
type AgeBand = typeof AGE_BANDS[number]
type Preferences = { age_band: AgeBand | null; marketing_opt_in: boolean }

async function requestPreferences(user: User, signal: AbortSignal, preferences?: Preferences): Promise<Preferences> {
  const token = await user.getIdToken()
  const response = await fetch('/api/me/audience-preferences', {
    method: preferences ? 'PUT' : 'GET',
    credentials: 'omit',
    cache: 'no-store',
    signal,
    headers: {
      Authorization: 'Bearer ' + token,
      ...(preferences && { 'Content-Type': 'application/json' }),
    },
    body: preferences ? JSON.stringify(preferences) : undefined,
  })
  if (!response.ok) throw new Error('Account preferences are temporarily unavailable.')
  return response.json() as Promise<Preferences>
}

export function AudiencePreferences({ user, initiallyOpen }: { user: User; initiallyOpen: boolean }) {
  const [open, setOpen] = useState(initiallyOpen)
  function toggle(event: SyntheticEvent<HTMLDetailsElement>) {
    setOpen(event.currentTarget.open)
  }

  return (
    <details className="upload-preferences" open={open} onToggle={toggle}>
      <summary>Account preferences <span>Optional</span></summary>
      {open && <PreferencesEditor user={user} />}
    </details>
  )
}

function PreferencesEditor({ user }: { user: User }) {
  const [values, setValues] = useState<Preferences | null>(null)
  const [retry, setRetry] = useState(0)
  const [saving, setSaving] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const write = useRef<AbortController | null>(null)
  useEffect(() => () => write.current?.abort(), [])

  useEffect(() => {
    const controller = new AbortController()
    void requestPreferences(user, controller.signal).then(result => {
      if (!controller.signal.aborted) setValues(result)
    }).catch(() => {
      if (!controller.signal.aborted) setError('Could not load preferences.')
    })
    return () => controller.abort()
  }, [user, retry])

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!values || saving) return
    const controller = new AbortController()
    write.current = controller
    setSaving(true)
    setNotice('')
    setError('')
    try {
      const result = await requestPreferences(user, controller.signal, values)
      if (!controller.signal.aborted) {
        setValues(result)
        setNotice(result.marketing_opt_in ? 'Preferences saved.' : 'Preferences saved. Promotional emails are off.')
      }
    } catch {
      if (!controller.signal.aborted) setError('Could not save your preferences. Please try again.')
    } finally {
      if (!controller.signal.aborted) setSaving(false)
    }
  }

  if (!values) return error ? (
    <div className="upload-preferences-form">
      <p className="upload-error" role="alert">{error}</p>
      <Pill size="sm" variant="ghost" onClick={() => { setError(''); setRetry(value => value + 1) }}>Try again</Pill>
    </div>
  ) : <p className="upload-auth-note" role="status">Loading preferences...</p>

  return (
    <form className="upload-preferences-form" onSubmit={save} aria-label="Optional account preferences">
      <label className="upload-field">
        Age range (optional)
        <select value={values.age_band ?? ''} disabled={saving} onChange={event => {
          const selected = AGE_BANDS.find(band => band === event.target.value) ?? null
          setValues({ ...values, age_band: selected })
          setNotice('')
        }}>
          <option value="">Prefer not to say</option>
          {AGE_BANDS.map(band => <option key={band} value={band}>{band}</option>)}
        </select>
      </label>
      <p className="upload-auth-note">Age ranges help us understand audiences in aggregate. No date of birth is collected.</p>
      <label className="upload-consent">
        <input type="checkbox" checked={values.marketing_opt_in} disabled={saving} onChange={event => {
          setValues({ ...values, marketing_opt_in: event.target.checked })
          setNotice('')
        }} />
        <span>I am 18 or older and want promotional emails about upcoming events, personalized using the artists recognized in clips I upload.</span>
      </label>
      <p className="upload-auth-note">This is separate from upload consent. You can turn promotional emails off anytime here or in My videos.</p>
      <Pill type="submit" size="sm" variant="ghost" disabled={saving}>{saving ? 'Saving...' : 'Save preferences'}</Pill>
      {notice && <p className="upload-auth-note" role="status">{notice}</p>}
      {error && <p className="upload-error" role="alert">{error}</p>}
    </form>
  )
}
