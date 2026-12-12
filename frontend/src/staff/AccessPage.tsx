import { useContext, useEffect, useState, type FormEvent } from 'react'
import { GoogleSignIn } from '../GoogleSignIn'
import { getAccessRoster, grantAccess, type AccessRoster, type InvitedRole } from '../admin/api'
import { Link } from '../ui/router'
import { StaffShell } from './StaffShell'
import { StaffAccessContext } from './staffAccessContext'
import './AccessPage.css'

const describe = (error: unknown) => error instanceof Error ? error.message : 'Could not update access.'

export default function AccessPage() {
  const auth = useContext(StaffAccessContext)
  return (
    <StaffShell title="Project access" intro="See who has access and choose what they can do." demo={false} scope="project">
      {auth.kind === 'loading' && <p role="status">Checking your Google account…</p>}
      {auth.kind === 'error' && <section className="card access-card"><p role="alert">{auth.message}</p><GoogleSignIn /></section>}
      {auth.kind === 'signed-out' && <section className="card access-card"><GoogleSignIn /></section>}
      {auth.kind === 'signed-in' && (auth.session.can_manage_access
        ? <AccessRosterView key={auth.session.email} />
        : <section className="card access-card">
            <h2>This page is for project owners</h2>
            <p>Your account can still open the live dashboard.</p>
            <Link to="/admin">Go to live dashboard</Link>
          </section>)}
    </StaffShell>
  )
}

function AccessRosterView() {
  const [roster, setRoster] = useState<AccessRoster | null>(null)
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<InvitedRole>('user')
  const [pending, setPending] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [revision, retry] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    void getAccessRoster(controller.signal).then((data) => {
      if (!controller.signal.aborted) {
        setRoster(data)
        setError('')
      }
    }).catch((reason: unknown) => {
      if (!controller.signal.aborted) setError(describe(reason))
    })
    return () => controller.abort()
  }, [revision])

  async function save(address: string, nextRole: InvitedRole) {
    if (pending) return false
    setPending(true)
    setNotice('')
    setError('')
    try {
      const updated = await grantAccess(address, nextRole)
      setRoster((current) => current && {
        ...current,
        people: [...current.people.filter((person) => person.email !== updated.email), updated]
          .sort((a, b) => a.email.localeCompare(b.email)),
      })
      setNotice(`Saved ${updated.role} access for ${updated.email}. No email was sent.`)
      return true
    } catch (reason) { setError(describe(reason)); return false }
    finally { setPending(false) }
  }

  async function add(e: FormEvent) {
    e.preventDefault()
    if (await save(email.trim(), role)) { setEmail(''); setRole('user') }
  }

  return (
    <div className="access-grid">
      <section className="card access-card" aria-labelledby="access-owners">
        <h2 id="access-owners">Owners</h2>
        <p>Only owners can manage people and change settings. These accounts can’t be changed here.</p>
        {roster && <ul className="access-list">{roster.owners.map((address) =>
          <li key={address}><span>{address}</span><strong>Owner</strong></li>)}</ul>}
      </section>
      <section className="card access-card" aria-labelledby="access-add">
        <h2 id="access-add">Add person</h2>
        <form className="access-form" onSubmit={(e) => void add(e)}>
          <label>Google email
            <input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </label>
          <label>Role
            <RoleSelect value={role} onChange={setRole} />
          </label>
          <button type="submit" className="pill pill-primary" disabled={pending || !roster}>Save access</button>
        </form>
        <p>Users can see live activity. Admins can also view private footage, but can’t change settings or add people.</p>
      </section>
      <section className="card access-card" aria-labelledby="access-members">
        <h2 id="access-members">Granted access</h2>
        <p>This list shows team grants, not everyone who signs in to the read-only dashboard.</p>
        {!roster && !error && <p role="status">Loading people…</p>}
        {roster?.people.length === 0 && <p>No other accounts have been granted access yet.</p>}
        {roster && roster.people.length > 0 && <ul className="access-list">
          {roster.people.map((person) => <li key={person.email}>
            <span>{person.email}</span>
            <MemberRole key={person.role} email={person.email} role={person.role} pending={pending} save={save} />
          </li>)}
        </ul>}
        {error && <p role="alert">{error} <button type="button" onClick={() => retry((n) => n + 1)}>Reload list</button></p>}
        {notice && <p role="status">{notice}</p>}
      </section>
    </div>
  )
}

function RoleSelect({ value, onChange, label }: {
  value: InvitedRole; onChange: (value: InvitedRole) => void; label?: string
}) {
  return (
    <select value={value} aria-label={label} onChange={(e) => onChange(e.target.value === 'admin' ? 'admin' : 'user')}>
      <option value="user">User</option>
      <option value="admin">Admin</option>
    </select>
  )
}

function MemberRole({ email, role, pending, save }: {
  email: string; role: InvitedRole; pending: boolean
  save: (email: string, role: InvitedRole) => Promise<boolean>
}) {
  const [choice, setChoice] = useState(role)
  return (
    <div className="access-role">
      <RoleSelect value={choice} onChange={setChoice} label={`Role for ${email}`} />
      <button type="button" disabled={pending || choice === role} onClick={() => void save(email, choice)}>
        Save role
      </button>
    </div>
  )
}
