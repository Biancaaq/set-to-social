import { useCallback, useRef, useState } from 'react'
import { type Editor, exportUrl, type Platform, postVideo, type Video } from '../admin/api'
import { DaVinciLogo, InstagramLogo, PremiereLogo, TikTokLogo } from '../ui/BrandLogos'
import { Pill } from '../ui/Pill'
import { useDismiss } from './useDismiss'

const PLATFORMS = [
  {
    id: 'tiktok',
    name: 'TikTok',
    Logo: TikTokLogo,
    label: 'Post to TikTok',
    question: "Send this video to your TikTok inbox? You finish the post in the TikTok app.",
    confirm: 'Send to TikTok',
    done: 'Sent to TikTok. Open the TikTok app to finish the post and paste the caption.',
  },
  {
    id: 'instagram',
    name: 'Instagram',
    Logo: InstagramLogo,
    label: 'Post to Instagram',
    question: 'Publish this video and its caption as a Reel now? Everyone who can see your account will see it.',
    confirm: 'Publish Reel',
    done: 'Posted to Instagram.',
  },
] as const

const EDITORS: { id: Editor; name: string; Logo: () => React.ReactNode }[] = [
  { id: 'premiere', name: 'Premiere Pro', Logo: PremiereLogo },
  { id: 'davinci', name: 'DaVinci Resolve', Logo: DaVinciLogo },
]

/** Posting a finished video and taking it into an editor. */
export function ShareVideo({
  video,
  connected,
  onPosted,
  children,
}: {
  video: Video
  connected: Record<Platform, boolean>
  onPosted: () => void
  /** The other actions, shown in the same row. */
  children?: React.ReactNode
}) {
  const [asking, setAsking] = useState<Platform | null>(null)
  const [sending, setSending] = useState<Platform | null>(null)
  const [error, setError] = useState('')
  const [exporting, setExporting] = useState<Editor | null>(null)
  const question = PLATFORMS.find((p) => p.id === asking)

  function post(platform: Platform) {
    setAsking(null)
    setSending(platform)
    setError('')
    postVideo(video.id, platform)
      .catch((e: unknown) => setError(e instanceof Error ? e.message : 'Something went wrong.'))
      .finally(() => {
        setSending(null)
        onPosted()
      })
  }

  const unconnected = PLATFORMS.filter((p) => !connected[p.id])

  return (
    <div className="video-share">
      <div className="select-row">
        {PLATFORMS.map(({ id, name, Logo, label }) => {
          const status = sending === id ? 'posting' : video.posts[id]?.status
          return (
            <Pill
              key={id}
              variant={connected[id] ? 'primary' : 'ghost'}
              disabled={!connected[id] || status === 'posting' || status === 'done'}
              title={connected[id] ? undefined : `${name} isn't connected on this server.`}
              onClick={() => setAsking(id)}
            >
              <Logo />
              {status === 'posting' ? `Posting to ${name}…` : status === 'done' ? `${id === 'tiktok' ? 'Sent' : 'Posted'} to ${name}` : label}
            </Pill>
          )
        })}
        {children}
        {video.can_reopen && <ExportMenu id={video.id} onExport={setExporting} />}
      </div>

      {exporting && (
        <p className="muted" role="status">
          Preparing your {EDITORS.find((e) => e.id === exporting)?.name} project. It holds the full original clips, so it can be
          several GB. The download appears in your browser once it's packed; this can take a minute or more.
        </p>
      )}

      {question && (
        <div className="video-confirm card" role="group" aria-label={question.label}>
          <p>{question.question}</p>
          <div className="select-row">
            <Pill size="sm" variant="violet" onClick={() => post(question.id)}>
              {question.confirm}
            </Pill>
            <Pill size="sm" variant="ghost" onClick={() => setAsking(null)}>
              Cancel
            </Pill>
          </div>
        </div>
      )}

      {error && (
        <p className="select-error" role="alert">
          {error}
        </p>
      )}
      {PLATFORMS.map(({ id, done }) => {
        const result = video.posts[id]
        if (result?.status === 'failed') {
          return (
            <p key={id} className="select-error" role="alert">
              {result.error}
            </p>
          )
        }
        if (result?.status !== 'done') return null
        return (
          <p key={id} className="muted" role="status">
            {done}{' '}
            {result.url && (
              <a href={result.url} target="_blank" rel="noreferrer">
                View it
              </a>
            )}
          </p>
        )
      })}
      {unconnected.length > 0 && (
        <p className="muted">{unconnected.map((p) => p.name).join(' and ')} not connected on this server.</p>
      )}
    </div>
  )
}

function ExportMenu({ id, onExport }: { id: number; onExport: (editor: Editor) => void }) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)

  const close = useCallback(() => setOpen(false), [])
  useDismiss(open, close, box)

  return (
    <div className="video-export" ref={box}>
      <Pill variant="ghost" aria-expanded={open} onClick={() => setOpen(!open)}>
        Export
        <span aria-hidden>▾</span>
      </Pill>
      {open && (
        <ul className="video-export-menu" aria-label="Export for further edits">
          {EDITORS.map(({ id: editor, name, Logo }) => (
            <li key={editor}>
              <a href={exportUrl(id, editor)} download onClick={() => {
                  setOpen(false)
                  onExport(editor)
                }}
              >
                <Logo />
                {name}
              </a>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
