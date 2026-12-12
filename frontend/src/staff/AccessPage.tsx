import { useContext, useEffect, useState, type FormEvent } from 'react'
import { GoogleSignIn } from '../GoogleSignIn'
import * as api from '../admin/api'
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
  const [roster, setRoster] = useState<api.AccessRoster | null>(null)
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<api.InvitedRole>('user')
  const [pending, setPending] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [revision, retry] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    void api.getAccessRoster(controller.signal).then((data) => {
      if (!controller.signal.aborted) {
        setRoster(data)
        setError('')
      }
    }).catch((reason: unknown) => {
      if (!controller.signal.aborted) setError(describe(reason))
    })
    return () => controller.abort()
  }, [revision])

  async function change(address: string, action: api.MemberAction, nextRole?: api.InvitedRole) {
    if (pending) return false
    setPending(true)
    setNotice('')
    setError('')
    try {
      const updated = await api.changeAccess(address, action, nextRole)
      setRoster((current) => {
        if (!current) return current
        const people = current.people.filter((person) => person.email !== updated.email)
        if (updated.status !== 'removed') people.push({ email: updated.email, role: updated.role, status: updated.status })
        return { ...current, people: people.sort((a, b) => a.email.localeCompare(b.email)) }
      })
      const detail = action === 'remove' ? 'Removed from the project'
        : action === 'suspend' ? 'Suspended'
          : action === 'restore' ? 'Restored' : `Saved ${updated.role} access for`
      setNotice(`${detail} ${updated.email}.`)
      return true
    } catch (reason) { setError(describe(reason)); return false }
    finally { setPending(false) }
  }

  async function add(e: FormEvent) {
    e.preventDefault()
    if (await change(email.trim(), 'grant', role)) { setEmail(''); setRole('user') }
  }
  return (
    <div className="access-grid">
      <section className="card access-card" aria-labelledby="access-owners">
        <h2 id="access-owners">Owners</h2>
        <p>Only owners can manage people and change settings. These accounts can’t be changed here.</p>
        {roster && <ul className="access-list">{(roster.owners ?? []).map((address) =>
          <li key={address}><span>{address}</span><strong>Permanent owner</strong></li>)}</ul>}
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
        <p>See who is an Admin, change roles, or suspend and remove access. This list does not include public read-only viewers.</p>
        {!roster && !error && <p role="status">Loading people…</p>}
        {roster?.people.length === 0 && <p>No other accounts have been granted access yet.</p>}
        {roster && roster.people.length > 0 && <ul className="access-list">
          {roster.people.map((person) => <MemberRow
            key={person.email + ':' + person.role + ':' + person.status}
            member={person} pending={pending} change={change}
          />)}
        </ul>}
        {error && <p role="alert">{error} <button type="button" onClick={() => retry((n) => n + 1)}>Reload list</button></p>}
        {notice && <p role="status">{notice}</p>}
      </section>
    </div>
  )
}

function RoleSelect({ value, onChange, label }: {
  value: api.InvitedRole; onChange: (value: api.InvitedRole) => void; label?: string
}) {
  return (
    <select value={value} aria-label={label} onChange={(e) => onChange(e.target.value === 'admin' ? 'admin' : 'user')}>
      <option value="user">User</option>
      <option value="admin">Admin</option>
    </select>
  )
}

function MemberRow({ member, pending, change }: {
  member: api.AccessMember
  pending: boolean
  change: (email: string, action: api.MemberAction, role?: api.InvitedRole) => Promise<boolean>
}) {
  const { email, role, status } = member
  const [choice, setChoice] = useState(role)
  const [confirm, setConfirm] = useState(false)
  const suspended = status === 'suspended'
  return (
    <li>
      <div className="access-person">
        <strong>{email}</strong>
        <span>{role === 'admin' ? 'Admin' : 'User'} · {suspended ? 'Suspended' : 'Active'}</span>
      </div>
      {confirm ? (
        <div className="access-confirm">
          <p>Remove access for this account? It can be added again manually.</p>
          <div className="access-role">
            <button type="button" disabled={pending} onClick={() => void change(email, 'remove')}>Confirm removal</button>
            <button type="button" disabled={pending} onClick={() => setConfirm(false)}>Cancel</button>
          </div>
        </div>
      ) : (
        <div className="access-role">
          {!suspended && <>
            <RoleSelect value={choice} onChange={setChoice} label={`Role for ${email}`} />
            <button type="button" disabled={pending || choice === role}
              onClick={() => void change(email, 'grant', choice)}>Save role</button>
          </>}
          <button type="button" disabled={pending} onClick={() => void change(email, suspended ? 'restore' : 'suspend')}>
            {suspended ? 'Restore' : 'Suspend'}
          </button>
          <button type="button" disabled={pending} onClick={() => setConfirm(true)}>Remove</button>
        </div>
      )}
    </li>
  )
}