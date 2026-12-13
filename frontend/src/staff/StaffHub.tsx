import { type CSSProperties, type FormEvent, useContext, useState } from 'react'
import { type Dashboard, videoUrl } from '../admin/api'
import { GoogleSignIn } from '../GoogleSignIn'
import { localDev } from '../localDev'
import { StaffAccessContext } from './staffAccessContext'
import { EVENT, formatTime, WRAPPED } from '../demo/data'
import { ClipArt } from '../ui/ClipArt'
import { Pill, PillLink } from '../ui/Pill'
import { Reveal } from '../ui/Reveal'
import { Link } from '../ui/router'
import { PhonePreview } from './PhonePreview'
import { derivePipeline, withEvent } from './pipeline'
import { StaffGate } from './StaffGate'
import { StaffShell } from './StaffShell'
import { usePipeline } from './usePipeline'

export default function StaffHub() {
  const pipeline = usePipeline()
  const access = useContext(StaffAccessContext)
  return (
    <StaffShell
      title={pipeline.data?.event.name ?? 'Your event'}
      pipeline={pipeline}
    >
      {!localDev && access.kind === 'signed-in' && <div className="card gate"><GoogleSignIn /></div>}
      <StaffGate pipeline={pipeline}>{(data) => <>
        <Overview data={data} />
        <section className="card step-note" aria-labelledby="hub-wrapped-title">
          <div>
            <h2 className="hub-wrapped-title" id="hub-wrapped-title">Festival Wrapped</h2>
            <p className="muted">Set when the festival-wide recap closes for uploads.</p>
          </div>
          <PillLink to={withEvent('/staff/wrapped', data.event.hashtag)} variant="ghost" size="sm">Manage Wrapped</PillLink>
        </section>
      </>}</StaffGate>
      {localDev && <p className="muted hub-local">Local app: no Google sign-in or production data.</p>}

      <details className="hub-sample">
        <summary>Sample data (not your event)</summary>
        <div className="hub-grid">
          <Reveal className="card hub-setlist">
            <h3 className="display display-m">Setlist</h3>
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

          <HubCard
            to="/w/festival"
            frame="var(--violet)"
            seed={28}
            big="1"
            title="Wrapped preview"
            text={`${WRAPPED.handle}'s night`}
            delay={0.1}
          />

          <CodeCheck />
        </div>
      </details>
    </StaffShell>
  )
}

function Overview({ data }: { data: Dashboard }) {
  const { next } = derivePipeline(data)
  const video = data.videos.at(0)
  return (
    <section className="video-stage" aria-label="Where the event is">
      {video && <PhonePreview src={videoUrl(video.id)} account={data.event.hashtag} caption={video.caption} />}
      <div className="hub-next">
        <p className="hub-next-text">{next.text}</p>
        <PillLink to={withEvent(next.path)} variant="violet">
          {next.label}
        </PillLink>
      </div>
    </section>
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
