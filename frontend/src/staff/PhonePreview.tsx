import { useRef, useState } from 'react'
import './phonePreview.css'

const RAIL = [
  'M12 20.5C4.5 15.6 2.5 12.2 2.5 8.9 2.5 6.2 4.6 4 7.3 4c2 0 3.6 1 4.7 2.6C13.1 5 14.7 4 16.7 4c2.7 0 4.8 2.2 4.8 4.9 0 3.3-2 6.7-9.5 11.6z',
  'M12 3C6.5 3 2 6.7 2 11.2c0 2.6 1.5 4.9 3.8 6.4L5 21l4-2.2c1 .2 2 .4 3 .4 5.5 0 10-3.6 10-8.1S17.5 3 12 3z',
  'M6 3h12v18l-6-4.2L6 21z',
  'M13 4l9 8-9 8v-4.5c-6 0-9 1.5-11 4.5 0-7 4-11 11-11.5z',
]

const still = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

/**
 * The finished video on a phone, laid out as a TikTok post, so staff see what fans will.
 * The screen around the video is a drawing: only the video and its controls work.
 */
export function PhonePreview({ src, account, caption }: { src: string; account: string; caption: string }) {
  const video = useRef<HTMLVideoElement>(null)
  const [playing, setPlaying] = useState(false)
  const [muted, setMuted] = useState(true)
  const [at, setAt] = useState(0)
  const [length, setLength] = useState(0)

  function toggle() {
    const el = video.current
    if (!el) return
    if (el.paused) void el.play().catch(() => undefined)
    else el.pause()
  }

  return (
    <div className="phone">
      <div className="phone-screen">
        <div className="phone-status" aria-hidden>
          <span>9:41</span>
          <span className="phone-island" />
          <svg viewBox="0 0 44 12">
            <path d="M0 12V8h3v4zm4 0V6h3v6zm4 0V3h3v9zm4 0V0h3v12z" />
            <path d="M24 12l-6-7c3.5-3.5 8.5-3.5 12 0z" />
            <rect x="33" y="2" width="11" height="8" rx="2" />
          </svg>
        </div>

        <div className="phone-feed">
          <video
            ref={video}
            src={src}
            autoPlay={!still()}
            muted={muted}
            loop
            playsInline
            preload="metadata"
            onPlay={() => setPlaying(true)}
            onPause={() => setPlaying(false)}
            onTimeUpdate={(e) => setAt(e.currentTarget.currentTime)}
            onLoadedMetadata={(e) => setLength(e.currentTarget.duration)}
          />
          <button type="button" className="phone-play" aria-label={playing ? 'Pause' : 'Play'} onClick={toggle}>
            {!playing && <span aria-hidden>▶</span>}
          </button>

          <p className="phone-tabs" aria-hidden>
            <span>Following</span>
            <strong>For You</strong>
          </p>
          <button type="button" className="phone-sound" aria-pressed={!muted} onClick={() => setMuted(!muted)}>
            {muted ? 'Sound off' : 'Sound on'}
          </button>

          <div className="phone-rail" aria-hidden>
            {RAIL.map((path) => (
              <svg key={path} viewBox="0 0 24 24">
                <path d={path} />
              </svg>
            ))}
            <span className="phone-disc" />
          </div>

          <div className="phone-caption">
            <strong translate="no">{account}</strong>
            <p>{caption}</p>
            <span aria-hidden>♫ Original sound</span>
          </div>

          <input
            type="range"
            className="phone-seek"
            aria-label="Position in the video"
            min={0}
            max={length || 0}
            step={0.1}
            value={at}
            onChange={(e) => {
              const time = Number(e.target.value)
              setAt(time)
              if (video.current) video.current.currentTime = time
            }}
          />
        </div>

        <div className="phone-chin" aria-hidden />
      </div>
    </div>
  )
}
