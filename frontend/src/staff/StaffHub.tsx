import { type CSSProperties, type FormEvent, lazy, Suspense, useState } from 'react'
import { CLIPS, DRAFTS, EVENT, formatTime, WRAPPED } from '../demo/data'
import { ClipArt } from '../ui/ClipArt'
import { Pill } from '../ui/Pill'
import { Reveal } from '../ui/Reveal'
import { Link } from '../ui/router'
import { InstagramStaff } from './InstagramStaff'
import { StaffShell } from './StaffShell'

const GoogleSignIn = lazy(() => import('../GoogleSignIn').then((module) => ({ default: module.GoogleSignIn })))
const googleConfigured = Boolean(
  import.meta.env.VITE_FIREBASE_API_KEY?.trim() && import.meta.env.VITE_FIREBASE_APP_ID?.trim(),
)

export default function StaffHub() {
  const synced = CLIPS.filter((c) => c.offset !== null).length
  const attention = CLIPS.filter((c) => ['unsynced', 'flagged', 'failed'].includes(c.status)).length

  return (
    <StaffShell
      title="Tonight's event"
      intro="Everything for one night: who's sending footage, what needs a look, drafts waiting for a swipe, and reward codes at the bar."
    >
      <div className="hub-grid">
        <Reveal className="card hub-signin">
          {googleConfigured ? (
            <Suspense fallback={<p className="muted">Loading organizer sign-in…</p>}>
              <GoogleSignIn />
            </Suspense>
          ) : (
            <section aria-label="Organizer sign-in">
              <h2>Organizer access</h2>
              <p>Sign in to your account. Fans do not need an account to submit footage.</p>
              <button type="button" disabled>
                Continue with Google
              </button>
              <p>Google sign-in is not configured in this environment.</p>
            </section>
          )}
        </Reveal>

        <HubCard
          to="/staff/footage"
          frame="var(--yellow)"
          seed={24}
          big={`${CLIPS.length}`}
          title="Clips in"
          text={`${synced} on the timeline · ${attention} need a look`}
          delay={0.05}
        />
        <HubCard
          to="/staff/review"
          frame="var(--pink)"
          seed={26}
          big={`${DRAFTS.length}`}
          title="Drafts to review"
          text="Swipe right to approve"
          delay={0.1}
        />
        <HubCard
          to="/w/festival"
          frame="var(--violet)"
          seed={28}
          big="1"
          title="Wrapped preview"
          text={`${WRAPPED.handle}'s night`}
          delay={0.15}
        />

        <Reveal className="card hub-setlist" delay={0.1}>
          <h2 className="display display-m">Setlist</h2>
          <ol>
            {EVENT.setlist.map((item) => (
              <li key={item.song}>
                <span className="hub-time">{formatTime(item.start)}</span>
                <span>{item.song}</span>
                <span className="muted">{item.artist}</span>
              </li>
            ))}
          </ol>
          <p className="muted">
            Reference audio: soundboard, {EVENT.duration / 60} min · Publishing confirmed for Nova Sector
          </p>
        </Reveal>

        <InstagramStaff />
        <CodeCheck />
      </div>
    </StaffShell>
  )
}

function HubCard(props: { to: string; frame: string; seed: number; big: string; title: string; text: string; delay: number }) {
  return (
    <Reveal delay={props.delay} className="hub-card-wrap">
      <Link to={props.to} className="hub-card framed media-zoom" style={{ '--frame': props.frame } as CSSProperties}>
        <ClipArt seed={props.seed} />
        <span className="hub-card-copy">
          <span className="display hub-card-big">{props.big}</span>
          <strong>{props.title}</strong>
          <span>{props.text}</span>
        </span>
      </Link>
    </Reveal>
  )
}

type CodeState = 'idle' | 'valid' | 'used' | 'unknown' | 'redeemed'

/** RW-2: a code is valid, already used or unknown, and can be redeemed once. */
function CodeCheck() {
  const [code, setCode] = useState('')
  const [state, setState] = useState<CodeState>('idle')
  const [redeemed, setRedeemed] = useState<string[]>(['SET-4M8P-DAN'])

  const normalized = code.trim().toUpperCase()
  const check = (e: FormEvent) => {
    e.preventDefault()
    if (!normalized) return
    if (redeemed.includes(normalized)) setState('used')
    else if (normalized === WRAPPED.reward.code) setState('valid')
    else setState('unknown')
  }

  const message = {
    idle: `Try ${WRAPPED.reward.code}, or SET-4M8P-DAN, which was already used.`,
    valid: `Valid: ${WRAPPED.reward.title}, for ${WRAPPED.handle}.`,
    used: 'Already used. Each code works once.',
    unknown: "Unknown code. Check the letters, or it's from another event.",
    redeemed: 'Redeemed. Hand it over.',
  }[state]

  return (
    <Reveal className="card hub-code" delay={0.15}>
      <h2 className="display display-m">Code check</h2>
      <form onSubmit={check} className="hub-code-form">
        <label className="sr-only" htmlFor="reward-code">
          Reward code
        </label>
        <input
          id="reward-code"
          value={code}
          onChange={(e) => {
            setCode(e.target.value)
            setState('idle')
          }}
          placeholder="SET-XXXX-XXXX"
          autoComplete="off"
          spellCheck={false}
        />
        <Pill type="submit" variant="violet">
          Check
        </Pill>
      </form>
      <p className={`hub-code-result is-${state}`} role="status">
        {message}
      </p>
      {state === 'valid' && (
        <Pill
          onClick={() => {
            setRedeemed((list) => [...list, normalized])
            setState('redeemed')
          }}
        >
          Redeem once
        </Pill>
      )}
    </Reveal>
  )
}
