import { type CSSProperties, type ReactNode, useCallback, useRef, useState } from 'react'
import { CLIPS, DRAFTS, handleOf } from '../demo/data'
import { ClipArt } from '../ui/ClipArt'
import { PillLink } from '../ui/Pill'
import { Reveal } from '../ui/Reveal'
import { SegmentedTabs } from '../ui/SegmentedTabs'
import { Link } from '../ui/router'
import { Room } from './Room'
import { useScrollProgress } from '../ui/useScrollProgress'
import { WarpedWord } from '../ui/WarpedWord'
import './landing.css'

export default function Landing() {
  return (
    <main className="landing">
      <Hero />
      <ClipCarousel />
      <Stats />
      <Features />
      <Audience />
      <DemoCta />
    </main>
  )
}

/* ------------------------------------------------------------------ Hero
 * Pinned for three screens of scrolling. The camera flies into a room of words
 * (0 -> 0.28), then through a field of phone clips that rush past (0.18 -> 1).
 */

// Where the flying clips sit: x and y in % of the screen from the centre, depth in px.
const FIELD = Array.from({ length: 26 }, (_, i) => {
  const a = i * 2.399963 // The golden angle spreads them evenly around the centre.
  const ring = 22 + ((i * 37) % 30)
  return {
    x: Math.cos(a) * ring * 1.5,
    y: Math.sin(a) * ring,
    // Unitless, so CSS can also use it for the fade (see .field-tile).
    z: -1200 - i * 110,
    w: 8 + ((i * 53) % 9),
    seed: i + 1,
  }
})

function Hero() {
  const ref = useRef<HTMLElement>(null)
  // The room and the field are each drawn only during their part of the scroll
  // (see .hero[data-tunnel] and .hero[data-field]), so the browser never composites
  // dozens of invisible 3D layers.
  const showPhases = useCallback((p: number) => {
    const el = ref.current
    if (!el) return
    const tunnel = p < 0.3
    const field = p > 0.17 && p < 0.999
    if (el.hasAttribute('data-tunnel') !== tunnel) el.toggleAttribute('data-tunnel', tunnel)
    if (el.hasAttribute('data-field') !== field) el.toggleAttribute('data-field', field)
  }, [])
  useScrollProgress(ref, showPhases)

  return (
    <section className="hero" ref={ref} aria-labelledby="hero-title" data-tunnel>
      <div className="hero-stage">
        <Room />

        <div className="field" aria-hidden>
          {FIELD.map((tile) => (
            <ClipArt
              key={tile.seed}
              seed={tile.seed}
              live={false}
              className="field-tile"
              style={
                {
                  '--x': `${tile.x}vw`,
                  '--y': `${tile.y}vh`,
                  '--z': tile.z,
                  '--w': `${tile.w}vw`,
                } as CSSProperties
              }
            />
          ))}
        </div>

        <div className="hero-copy">
          <h1 id="hero-title" className="hero-title">
            <span>The crowd films it.</span>
            <span>You post it tonight.</span>
          </h1>
          <div className="hero-actions">
            <PillLink to="/e/DemoFestMainStage">Upload your clips</PillLink>
            <PillLink to="/staff/review" variant="ghost">
              See the review
            </PillLink>
          </div>
        </div>
      </div>
    </section>
  )
}

/* ------------------------------------------------------------------ Carousel */

function ClipCarousel() {
  const [index, setIndex] = useState(0)
  const [playing, setPlaying] = useState(true)
  const slides = DRAFTS
  const go = (step: number) => setIndex((i) => (i + step + slides.length) % slides.length)

  return (
    <section className="carousel" aria-roledescription="carousel" aria-label="Official clips from tonight">
      <div className="carousel-track" style={{ transform: `translateX(calc(${-index} * (var(--slide) + var(--gap))))` }}>
        {slides.map((draft, i) => (
          <article
            key={draft.id}
            className={`carousel-slide ${i === index ? 'is-active' : ''} ${playing ? '' : 'is-paused'}`}
            aria-roledescription="slide"
            aria-label={`${i + 1} of ${slides.length}: ${draft.moment.song}`}
            aria-hidden={i !== index}
          >
            {/* Blurred, so it stays still: blurring a moving picture costs every frame. */}
            <ClipArt seed={draft.seed} className="carousel-bg" live={false} />
            <ClipArt seed={draft.seed} className="carousel-phone" live={playing && i === index}>
              <span className="carousel-chip chip chip-violet">{draft.moment.mood}</span>
            </ClipArt>
            <div className="carousel-caption">
              <p className="display display-m">{draft.moment.song}</p>
              <p>
                {draft.moment.contributors.map(handleOf).filter((h) => h !== 'A fan').join('  ·  ')}
              </p>
            </div>
          </article>
        ))}
      </div>

      {/* Laid over the active slide, the same size. */}
      <div className="carousel-controls">
        <button type="button" className="round carousel-prev" aria-label="Previous clip" onClick={() => go(-1)}>
          ‹
        </button>
        <button type="button" className="round carousel-next" aria-label="Next clip" onClick={() => go(1)}>
          ›
        </button>
        <button type="button" className="pill pill-primary pill-sm carousel-play" onClick={() => setPlaying(!playing)}>
          {playing ? 'Pause' : 'Play'}
        </button>
      </div>
    </section>
  )
}

/* ------------------------------------------------------------------ Stats
 * Huge numbers on the inside of a slowly turning cylinder.
 */

const STATS = [
  { n: '5+', label: ['phones', 'per song'], color: 'var(--cyan)' },
  { n: '30S', label: ['official', 'clips'], color: 'var(--yellow)' },
  { n: '10MIN', label: ['to the', 'first draft'], color: 'var(--green)' },
  { n: '1', label: ['frame of', 'sync error'], color: 'var(--pink)' },
  { n: '3+', label: ['authors', 'per clip'], color: 'var(--coral)' },
  { n: '0', label: ['editing', 'hours'], color: 'var(--violet-hi)' },
]

function Stats() {
  return (
    <section className="stats" aria-label="SetToSocial in numbers">
      <ul className="sr-only">
        {STATS.map((s) => (
          <li key={s.n}>
            {s.n} {s.label.join(' ')}
          </li>
        ))}
      </ul>
      <Reveal className="stats-view">
        <div className="stats-ring" aria-hidden>
          {STATS.map((s, i) => (
            <div key={i} className="stat" style={{ '--i': i, '--c': s.color } as CSSProperties}>
              <span className="stat-n">{s.n}</span>
              <span className="stat-label">
                {s.label[0]}
                <br />
                {s.label[1]}
              </span>
            </div>
          ))}
        </div>
      </Reveal>
    </section>
  )
}

/* ------------------------------------------------------------------ Features */

function Features() {
  return (
    <div className="features">
      <Feature
        id="upload"
        word="UPLOAD"
        color="var(--pink)"
        title={['Scan, film,', 'send. Done.']}
        text="Fans open the event's link from a QR code and send what they filmed, straight from the phone's browser. No app, no password, and uploads carry on after the signal drops."
        to="/e/DemoFestMainStage"
        cta="Try the upload page"
      >
        <UploadDemo />
      </Feature>
      <Feature
        id="sync"
        word="SYNC"
        color="var(--yellow)"
        title={['Every phone,', 'one timeline']}
        text="Each clip's audio is matched to the soundboard recording, so a moment filmed by twelve people lines up to the frame. Clips it isn't sure about are set aside for staff, never guessed."
        to="/staff/footage"
        cta="Open the footage"
        flip
      >
        <SyncDemo />
      </Feature>
      <Feature
        id="cut"
        word="CUT"
        color="var(--green)"
        title={['Best angles,', 'on the beat']}
        text="The moments most people filmed are scored for sharpness, light and movement, then cut on the beat from the HD originals into a 9:16 video, with every author credited."
        to="/staff/review"
        cta="Swipe the drafts"
      >
        <CutDemo />
      </Feature>
      <Feature
        id="wrapped"
        word="WRAPPED"
        color="var(--cyan)"
        title={['A recap for', 'every fan']}
        text="Everyone who sent a usable clip gets their own story of the night: what they filmed, their best shot, whether they made the official video, and a reward."
        to="/w/demo"
        cta="Open a Wrapped"
        flip
      >
        <WrappedDemo />
      </Feature>
    </div>
  )
}

function Feature({
  id,
  word,
  color,
  title,
  text,
  to,
  cta,
  flip = false,
  children,
}: {
  id: string
  word: string
  color: string
  title: [string, string]
  text: string
  to: string
  cta: string
  flip?: boolean
  children: ReactNode
}) {
  return (
    <section id={id} className={`feature ${flip ? 'is-flipped' : ''}`} aria-labelledby={`${id}-title`}>
      <div className="feature-copy">
        <Reveal>
          <h2 id={`${id}-title`} className="display display-l">
            {title[0]}
            <br />
            {title[1]}
          </h2>
        </Reveal>
        <Reveal delay={0.08}>
          <p className="lede">{text}</p>
        </Reveal>
        <Reveal delay={0.16} className="feature-actions">
          <PillLink to={to} variant="soft">
            {cta}
          </PillLink>
          <PillLink to="/#demo" variant="ghost">
            The demo story
          </PillLink>
        </Reveal>
      </div>
      <Reveal className="feature-media">
        <WarpedWord text={word} color={color} tilt={flip ? 6 : -6} />
        <div className="card feature-card" style={{ '--accent': color } as CSSProperties}>
          {children}
        </div>
      </Reveal>
    </section>
  )
}

function UploadDemo() {
  const files = [
    { name: 'IMG_4410.MOV', size: '182 MB', state: 'Sent', p: 100 },
    { name: 'IMG_4412.MOV', size: '96 MB', state: 'Uploading', p: 64 },
    { name: 'IMG_4415.MOV', size: '240 MB', state: 'Waiting for signal…', p: 22 },
  ]
  return (
    <div className="demo-upload">
      <ClipArt seed={3} className="demo-upload-bg" live={false} />
      <div className="demo-phone">
        <p className="demo-phone-tag">#DemoFestMainStage</p>
        <p className="display demo-phone-title">Send us your clips</p>
        {files.map((f, i) => (
          <div key={f.name} className="demo-file" style={{ '--p': `${f.p}%`, '--i': i } as CSSProperties}>
            <div className="demo-file-top">
              <span>{f.name}</span>
              <span>{f.size}</span>
            </div>
            <div className="demo-bar">
              <div />
            </div>
            <small className={f.p === 100 ? 'is-done' : ''}>{f.state}</small>
          </div>
        ))}
      </div>
    </div>
  )
}

function SyncDemo() {
  const lanes = CLIPS.filter((c) => c.offset !== null).slice(0, 6)
  return (
    <div className="demo-sync">
      <div className="demo-sync-ref">
        <span className="demo-sync-label">Soundboard</span>
        <Waveform count={48} seed={1} />
      </div>
      {lanes.map((clip, i) => (
        <div key={clip.id} className="demo-lane" style={{ '--start': `${(i * 13) % 42}%`, '--len': `${30 + ((i * 17) % 35)}%`, '--i': i } as CSSProperties}>
          <span className="demo-sync-label">{handleOf(clip.contributor)}</span>
          <div className="demo-lane-clip">
            <Waveform count={18} seed={i + 2} />
          </div>
        </div>
      ))}
      <div className="demo-playhead" />
    </div>
  )
}

function Waveform({ count, seed }: { count: number; seed: number }) {
  return (
    <div className="wave">
      {Array.from({ length: count }, (_, i) => (
        <span key={i} style={{ '--h': `${25 + ((i * 37 + seed * 11) % 75)}%`, '--d': `${((i * 7 + seed) % 10) * -0.12}s` } as CSSProperties} />
      ))}
    </div>
  )
}

function CutDemo() {
  const seeds = [5, 3, 8, 11]
  return (
    <div className="demo-cut">
      <div className="demo-cut-phone">
        {seeds.map((s, i) => (
          <ClipArt key={s} seed={s} className="demo-cut-shot" style={{ '--i': i } as CSSProperties}>
            <span className="chip demo-cut-credit">{handleOf(['c4', 'c1', 'c2', 'c3'][i])}</span>
          </ClipArt>
        ))}
      </div>
      <div className="demo-beats" aria-hidden>
        {Array.from({ length: 16 }, (_, i) => (
          <span key={i} className={i % 4 === 0 ? 'is-cut' : ''} style={{ '--i': i } as CSSProperties} />
        ))}
      </div>
      <p className="demo-cut-note">Cuts every 4 beats · energetic · flash on the drop</p>
    </div>
  )
}

function WrappedDemo() {
  return (
    <div className="demo-wrapped">
      {[
        { bg: 'var(--violet)', big: '7', small: 'clips you filmed' },
        { bg: 'var(--yellow)', big: '3', small: 'songs you caught' },
        { bg: 'var(--green)', big: '11.6S', small: 'of you in the official clip' },
      ].map((card, i) => (
        <div key={card.big} className="demo-story" style={{ '--bg': card.bg, '--i': i } as CSSProperties}>
          <span className="demo-story-bars">
            <i />
            <i />
            <i />
          </span>
          <span className="display demo-story-big">{card.big}</span>
          <span className="demo-story-small">{card.small}</span>
        </div>
      ))}
    </div>
  )
}

/* ------------------------------------------------------------------ Audience */

const AUDIENCE = {
  fans: {
    label: 'Fans',
    text: 'Scan the code on the screens, send what you filmed, and get your own recap of the night. If your clip makes the official video, you get the credit and a reward.',
    cards: [
      { seed: 6, tag: 'No app', title: 'Straight from the browser' },
      { seed: 12, tag: 'Bad signal? Fine', title: 'Uploads pick up where they stopped' },
      { seed: 18, tag: 'Wrapped', title: 'Your night in five cards' },
    ],
  },
  staff: {
    label: 'Staff',
    text: 'Upload your own footage and the soundboard recording, enter the setlist, and review finished drafts on your phone. No editing software, no timeline to scrub.',
    cards: [
      { seed: 7, tag: 'Soundboard sync', title: 'Every clip placed to the frame' },
      { seed: 13, tag: 'Swipe', title: 'Approve a draft in one move' },
      { seed: 19, tag: 'Rewards', title: 'Check a code at the bar' },
    ],
  },
  organizers: {
    label: 'Organizers',
    text: 'Post while people still care. The first draft lands minutes after the last upload, rendered in HD, captioned with the hashtag and credits, ready to download or publish.',
    cards: [
      { seed: 2, tag: 'Same evening', title: 'First draft in minutes' },
      { seed: 14, tag: 'Credits', title: 'Every author in the caption' },
      { seed: 20, tag: 'Rights', title: 'Publishing confirmed per artist' },
    ],
  },
  authors: {
    label: 'Post authors',
    text: 'Already posted your video? You get a personal link to send the original. Nothing you posted is used in an official clip until you say yes and upload it.',
    cards: [
      { seed: 9, tag: 'Your call', title: 'Used only if you accept' },
      { seed: 15, tag: 'Original quality', title: 'Send the HD file, not the repost' },
      { seed: 21, tag: 'Credit', title: 'Your handle on the video' },
    ],
  },
}

type AudienceId = keyof typeof AUDIENCE

function Audience() {
  const [tab, setTab] = useState<AudienceId>('fans')
  const tabs = (Object.keys(AUDIENCE) as AudienceId[]).map((id) => ({ id, label: AUDIENCE[id].label }))
  const current = AUDIENCE[tab]

  return (
    <section className="audience wrap" aria-labelledby="audience-title">
      <Reveal>
        <h2 id="audience-title" className="display audience-title">
          Made for
          <svg className="audience-wave" viewBox="0 0 120 60" aria-hidden>
            {[8, 22, 36, 50, 64, 78, 92, 106].map((x, i) => (
              <rect key={x} x={x - 4} y={30 - [10, 22, 14, 28, 18, 26, 12, 20][i]} width="8" height={[10, 22, 14, 28, 18, 26, 12, 20][i] * 2} rx="4" />
            ))}
          </svg>
          the room
        </h2>
      </Reveal>
      <SegmentedTabs tabs={tabs} value={tab} onChange={setTab} label="Who it's for" idPrefix="audience" />
      <div id="audience-panel" role="tabpanel" aria-labelledby={`audience-tab-${tab}`} className="audience-panel" key={tab}>
        <p className="audience-text">{current.text}</p>
        <div className="audience-cards">
          {current.cards.map((card) => (
            <article key={card.seed} className="card audience-card media-zoom">
              <ClipArt seed={card.seed} className="audience-art" />
              <div className="audience-card-copy">
                <span className="chip">{card.tag}</span>
                <h3>{card.title}</h3>
              </div>
            </article>
          ))}
        </div>
      </div>
    </section>
  )
}

/* ------------------------------------------------------------------ Demo CTA */

const DEMO_STEPS = [
  { n: '01', title: 'Upload from your phone', text: 'Open the event page and send a clip.', to: '/e/DemoFestMainStage', frame: 'var(--green)', seed: 22 },
  { n: '02', title: 'Watch it land', text: 'See every clip on the synced timeline.', to: '/staff/footage', frame: 'var(--yellow)', seed: 24 },
  { n: '03', title: 'Swipe to approve', text: 'Approve a finished, credited video.', to: '/staff/review', frame: 'var(--pink)', seed: 26 },
  { n: '04', title: 'Open the Wrapped', text: 'See the fan made the cut.', to: '/w/demo', frame: 'var(--violet)', seed: 28 },
]

function DemoCta() {
  const scroller = useRef<HTMLDivElement>(null)
  const scroll = useCallback((dir: number) => {
    const el = scroller.current
    if (el) el.scrollBy({ left: dir * el.clientWidth * 0.8, behavior: 'smooth' })
  }, [])

  return (
    <section id="demo" className="demo-cta" aria-labelledby="demo-title">
      <Reveal className="demo-cta-head wrap">
        <h2 id="demo-title" className="display display-xl">
          Run the demo
          <br />
          story tonight
        </h2>
        <p className="lede">
          Scan, upload, watch it sync, swipe to approve, and open the fan's Wrapped. Four
          screens, one evening.
        </p>
        <PillLink to="/e/DemoFestMainStage">Start with an upload</PillLink>
      </Reveal>

      <div className="demo-cta-row" ref={scroller}>
        {DEMO_STEPS.map((step, i) => (
          <Reveal key={step.n} delay={i * 0.08} className="demo-cta-item">
            <Link to={step.to} className="demo-cta-card framed media-zoom" style={{ '--frame': step.frame } as CSSProperties}>
              <ClipArt seed={step.seed} />
              <span className="demo-cta-copy">
                <span className="display demo-cta-n">{step.n}</span>
                <span className="display display-m">{step.title}</span>
                <span>{step.text}</span>
              </span>
            </Link>
          </Reveal>
        ))}
      </div>
      <div className="demo-cta-arrows wrap">
        <button type="button" className="round" aria-label="Scroll back" onClick={() => scroll(-1)}>
          ‹
        </button>
        <button type="button" className="round" aria-label="Scroll on" onClick={() => scroll(1)}>
          ›
        </button>
      </div>
    </section>
  )
}
