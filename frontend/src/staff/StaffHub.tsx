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
import { derivePipeline, formatLength, type StepId, type StepState, withEvent } from './pipeline'
import { StaffGate } from './StaffGate'
import { StaffShell } from './StaffShell'
import { usePipeline } from './usePipeline'

const ABOUT: Record<StepId, string> = {
  upload: 'Add videos here, or share the fan page. Each one is made smaller on the server.',
  sync: 'Lines the clips up by their sound, on its own.',
  select: 'Drafts are prepared on their own. Swipe through their shots or pick from a list, then render.',
  video: 'Watch the finished videos, copy their captions and download them.',
}

const STATE: Record<StepState, { word: string; chip: string }> = {
  todo: { word: 'To do', chip: 'chip-muted' },
  active: { word: 'Now', chip: 'chip-violet' },
  done: { word: 'Done', chip: '' },
  attention: { word: 'Needs a look', chip: 'chip-coral' },
}

export default function StaffHub() {
  const pipeline = usePipeline()
  const access = useContext(StaffAccessContext)
  return (
    <StaffShell
      title={pipeline.data?.event.name ?? 'Your event'}
      intro="Three steps from the footage to the finished videos. Each one shows where you are and what to do next."
      pipeline={pipeline}
    >
      {!localDev && access.kind === 'signed-in' && <div className="card gate"><GoogleSignIn /></div>}
      {localDev && <p className="card step-note">Local app · No Google sign-in or production data. Each clip counts as its own camera, so one person can try it.</p>}
      <StaffGate pipeline={pipeline}>{(data) => <>
        <Steps data={data} />
        <section className="card hub-next" aria-labelledby="hub-wrapped-title">
          <div>
            <h2 className="display display-m" id="hub-wrapped-title">Festival Wrapped</h2>
            <p className="muted">Set when the festival-wide recap closes for uploads.</p>
          </div>
          <PillLink to={withEvent('/staff/wrapped', data.event.hashtag)} variant="violet">Manage Wrapped</PillLink>
        </section>
      </>}</StaffGate>

      <section className="hub-sample" aria-labelledby="sample-title">
        <h2 id="sample-title" className="display display-m">
          Sample data
        </h2>
        <p className="muted">These are examples, not your event. They aren't connected to anything yet.</p>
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
      </section>
    </StaffShell>
  )
}

function Steps({ data }: { data: Dashboard }) {
  const { steps, next } = derivePipeline(data)
  const video = data.videos.at(0)
  return (
    <>
      <section className="card hub-next" aria-labelledby="next-title">
        <div>
          <p className="eyebrow" id="next-title">
            Next
          </p>
          <p className="hub-next-text">{next.text}</p>
        </div>
        <PillLink to={withEvent(next.path)} variant="violet">
          {next.label}
        </PillLink>
      </section>

      <ol className="hub-steps" aria-label="The three steps">
        {steps.map((step, i) => (
          <li key={step.id} className={`card hub-step is-${step.state}`}>
            <span className="hub-step-top">
              <span className="display hub-step-n" aria-hidden>
                {i + 1}
              </span>
              <span className={`chip ${STATE[step.state].chip}`}>{STATE[step.state].word}</span>
            </span>
            <h2 className="display display-m">{step.label}</h2>
            <p className="hub-step-count">{step.summary}</p>
            <p className="muted">{ABOUT[step.id]}</p>
            <PillLink to={withEvent(step.path)} variant="ghost" size="sm" aria-label={`Open ${step.label}`}>
              Open
            </PillLink>
          </li>
        ))}
      </ol>

      {video && (
        <section className="card hub-video" aria-labelledby="hub-video-title">
          <video src={videoUrl(video.id)} controls playsInline preload="metadata" />
          <div className="hub-video-info">
            <h2 id="hub-video-title" className="display display-m">
              Latest video
            </h2>
            <p className="muted">
              {formatLength(video.seconds)} · {video.mood} · made{' '}
              {new Date(video.created_at).toLocaleString()}
            </p>
            <PillLink to={withEvent('/staff/video')} variant="ghost" size="sm">
              Caption and download
            </PillLink>
          </div>
        </section>
      )}
    </>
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
