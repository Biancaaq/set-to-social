import { type CSSProperties, type ReactNode, useCallback, useRef, useState } from 'react'
import { CLIPS, DRAFTS, handleOf } from '../demo/data'
import { uploadPath } from '../eventLink'
import { PillLink } from '../ui/Pill'
import { Reveal } from '../ui/Reveal'
import { SegmentedTabs } from '../ui/SegmentedTabs'
import { FestivalWall } from './FestivalWall'
import { Room } from './Room'
import { Credit, Shot } from './Shot'
import { festivalName, pickShot, useFestivalShots, useReducedMotion } from './useFestivalShots'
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
      <FestivalWall />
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
    const field = p > 0.17 && p < 1
    if (el.hasAttribute('data-tunnel') !== tunnel) el.toggleAttribute('data-tunnel', tunnel)
    if (el.hasAttribute('data-field') !== field) el.toggleAttribute('data-field', field)
  }, [])
  useScrollProgress(ref, showPhases)
  const shots = useFestivalShots()
  const reduced = useReducedMotion()
  // Repeat pictures across the field only if there are enough not to look like copies;
  // with fewer, each shows once and the other tiles stay drawn.
  const tileShot = (i: number) => (shots.length >= 8 ? pickShot(shots, i) : shots[i])

  return (
    <section className="hero" ref={ref} aria-labelledby="hero-title" data-tunnel>
      <div className="hero-stage">
        <Room />

        <div className="field" aria-hidden>
          {/* Stills only: two dozen videos moving in 3D would drop frames. */}
          {FIELD.map((tile, i) => (
            <Shot
              key={tile.seed}
              shot={tileShot(i)}
              seed={tile.seed}
              alt=""
              // There's no flight with reduced motion, so nothing to load ahead for.
              eager={!reduced}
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
            <PillLink to={uploadPath}>Upload your clips</PillLink>
            <PillLink to="/staff/review" variant="ghost">
              Make the video
            </PillLink>
          </div>
        </div>
      </div>
    </section>
  )
}

/* ------------------------------------------------------------------ Carousel */

/** Fewer real shots than this and the carousel keeps the drawn demo drafts. */
const MIN_SLIDES = 3
const MAX_SLIDES = 6

function ClipCarousel() {
  const [index, setIndex] = useState(0)
  const [choice, setPlaying] = useState<boolean | null>(null)
  const reduced = useReducedMotion()
  // Nothing moves on its own with reduced motion, until Play is pressed.
  const playing = choice ?? !reduced
  const shots = useFestivalShots()

  // Real footage carries its own festival and credit: the demo's songs and fan handles
  // belong to the drawn drafts only.
  const real = shots.length >= MIN_SLIDES
  const slides = real
    ? shots.slice(0, MAX_SLIDES).map((shot, i) => ({
        id: shot.id,
        seed: i + 1,
        shot,
        title: festivalName(shot),
        mood: undefined,
        by: <Credit shot={shot} />,
      }))
    : DRAFTS.map((draft) => ({
        id: draft.id,
        seed: draft.seed,
        shot: undefined,
        title: draft.moment.song,
        mood: draft.moment.mood,
        by: draft.moment.contributors.map(handleOf).filter((h) => h !== 'A fan').join('  ·  '),
      }))
  const current = index % slides.length
  const go = (step: number) => setIndex((current + step + slides.length) % slides.length)

  return (
    <section
      className="carousel"
      aria-roledescription="carousel"
      aria-label={real ? 'Moments from real festivals' : 'Official clips from tonight'}
    >
      <div className="carousel-track" style={{ transform: `translateX(calc(${-current} * (var(--slide) + var(--gap))))` }}>
        {slides.map((slide, i) => {
          const active = i === current
          const motion = !active ? 'still' : playing ? 'play' : 'hold'
          const chip = slide.mood && <span className="carousel-chip chip chip-violet">{slide.mood}</span>
          return (
            <article
              key={slide.id}
              className={`carousel-slide ${active ? 'is-active' : ''} ${playing ? '' : 'is-paused'}`}
              aria-roledescription="slide"
              aria-label={`${i + 1} of ${slides.length}: ${slide.title}`}
              aria-hidden={!active}
              // Keeps the credit links of the other slides out of the tab order.
              inert={!active}
            >
              {slide.shot?.orientation === 'landscape' ? (
                // A wide picture fills the slide instead of being cropped to a phone.
                <Shot shot={slide.shot} seed={slide.seed} className="carousel-wide" motion={motion} />
              ) : (
                <>
                  {/* Blurred, so it stays still: blurring a moving picture costs every frame. */}
                  <Shot shot={slide.shot} seed={slide.seed} className="carousel-bg" alt="" live={false} />
                  <Shot
                    shot={slide.shot}
                    seed={slide.seed}
                    className="carousel-phone"
                    motion={motion}
                    live={playing && active}
                  >
                    {chip}
                  </Shot>
                </>
              )}
              <div className="carousel-caption">
                <p className="display display-m">{slide.title}</p>
                <p>{slide.by}</p>
              </div>
            </article>
          )
        })}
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
        text="Fans open the event's link from a QR code and send what they filmed, straight from the phone's browser. Fans verify their email without a password, and uploads carry on after the signal drops."
        to={uploadPath}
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
        to="/staff/sync"
        cta="Open the sync"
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
        cta="Choose the shots"
      >
        <CutDemo />
      </Feature>
      <Feature
        id="wrapped"
        word="WRAPPED"
        color="var(--cyan)"
        title={['A recap for', 'every fan']}
        text="Everyone who sent a usable clip gets their own story of the night: what they filmed, their best shot, whether they made the official video, and a reward."
        to="/w/festival"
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
          <PillLink to="/#start" variant="ghost">
            How a night runs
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
  const shots = useFestivalShots()
  return (
    <div className="demo-upload">
      <Shot shot={pickShot(shots, 2)} seed={3} className="demo-upload-bg" alt="" />
      <div className="demo-phone">
        <p className="demo-phone-tag">#FestivalMainStage</p>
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
  const shots = useFestivalShots()
  return (
    <div className="demo-cut">
      <div className="demo-cut-phone">
        {seeds.map((s, i) => {
          const shot = pickShot(shots, i + 3, seeds.length)
          return (
            <Shot key={s} shot={shot} seed={s} alt="" live className="demo-cut-shot" style={{ '--i': i } as CSSProperties}>
              {/* A real picture is never labelled with one of the demo's fans. */}
              <span className="chip demo-cut-credit">
                {shot ? festivalName(shot) : handleOf(['c4', 'c1', 'c2', 'c3'][i])}
              </span>
            </Shot>
          )
        })}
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
  const shots = useFestivalShots()
  const reduced = useReducedMotion()
  // Each tab starts further along, after the pictures the carousel opens with.
  const first = MAX_SLIDES + tabs.findIndex((t) => t.id === tab) * current.cards.length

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
          {current.cards.map((card, i) => {
            const shot = pickShot(shots, first + i, current.cards.length)
            return (
              <article key={card.seed} className="card audience-card media-zoom">
                <Shot shot={shot} seed={card.seed} className="audience-art" motion={reduced ? 'still' : 'play'} />
                <div className="audience-card-copy">
                  <span className="chip">{card.tag}</span>
                  <h3>{card.title}</h3>
                  {shot && (
                    <small className="audience-credit">
                      {festivalName(shot)} · <Credit shot={shot} />
                    </small>
                  )}
                </div>
              </article>
            )
          })}
        </div>
      </div>
    </section>
  )
}

/* ------------------------------------------------------------------ Demo CTA */

function DemoCta() {
  return (
    <section id="start" className="demo-cta" aria-labelledby="start-title">
      <Reveal className="demo-cta-head wrap">
        <h2 id="start-title" className="display display-xl">
          Try it
          <br />
          tonight
        </h2>
        <p className="lede">
          Scan, upload, watch it sync, swipe to approve, and open the fan's Wrapped. Four
          screens, one evening.
        </p>
        <PillLink to={uploadPath}>Start with an upload</PillLink>
      </Reveal>

    </section>
  )
}
