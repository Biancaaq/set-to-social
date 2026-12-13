import { useContext, useState } from 'react'
import { cancelReview, type Clip, type Dashboard, reopenVideo, retrySelection, type Video, videoUrl } from '../admin/api'
import { navigate } from '../ui/navigation'
import { Pill, PillLink } from '../ui/Pill'
import { activeJobs, failedJobs, formatLength, withEvent } from './pipeline'
import { StaffGate } from './StaffGate'
import { StaffShell } from './StaffShell'
import { ShareVideo } from './ShareVideo'
import { canEditPipeline, StaffAccessContext } from './staffAccessContext'
import { usePipeline, type Pipeline } from './usePipeline'

const message = (e: unknown) => (e instanceof Error ? e.message : 'Something went wrong.')

/** The Video step: the videos being made, then every finished one with its caption and clips. */
export default function VideoPage() {
  const pipeline = usePipeline()
  const canEdit = canEditPipeline(useContext(StaffAccessContext))
  return (
    <StaffShell
      title="Video"
      intro="The finished videos, their captions, and the clips they were made from."
      pipeline={pipeline}
      step="video"
    >
      <StaffGate pipeline={pipeline}>{(data) => <VideoBody data={data} canEdit={canEdit} pipeline={pipeline} />}</StaffGate>
    </StaffShell>
  )
}

/** The Select screen with one draft open. */
function openDraft(id: number) {
  const to = withEvent('/staff/review')
  navigate(`${to}${to.includes('?') ? '&' : '?'}draft=${id}`)
}

function VideoBody({ data, canEdit, pipeline }: { data: Dashboard; canEdit: boolean; pipeline: Pipeline }) {
  const [asking, setAsking] = useState(false)
  const [error, setError] = useState('')
  const { videos } = data
  const making = activeJobs(data)
  const failed = failedJobs(data)

  function ask(action: Promise<unknown>) {
    setAsking(true)
    setError('')
    action
      .catch((e: unknown) => setError(message(e)))
      .finally(() => {
        setAsking(false)
        pipeline.refresh()
      })
  }

  return (
    <>
      {error && (
        <p className="select-error" role="alert">
          {error}
        </p>
      )}

      {making.map((job, i) => (
        <section key={job.id} className="card step-note" aria-label="A video being made">
          <p role="status">
            <span className="spinner" aria-hidden />{' '}
            {job.status === 'running' ? `${job.stage ?? 'Starting'}…` : `Waiting its turn${making.length > 1 ? ` (${i + 1} of ${making.length})` : ''}…`}
          </p>
        </section>
      ))}

      {failed.map((job) => (
        <section key={job.id} className="card step-note">
          <p role="alert">{job.error ?? 'The video could not be made.'}</p>
          {canEdit && (
            <div className="select-row">
              {job.can_retry && (
                <Pill size="sm" variant="violet" disabled={asking} onClick={() => ask(retrySelection(job.id).then(() => openDraft(job.id)))}>
                  Choose again
                </Pill>
              )}
              <Pill size="sm" variant="ghost" disabled={asking} onClick={() => ask(cancelReview(job.id))}>
                Discard
              </Pill>
            </div>
          )}
        </section>
      ))}

      {videos.map((video, i) => (
        <VideoCard
          key={video.id}
          video={video}
          title={videos.length > 1 ? `Video ${videos.length - i}` : 'Your video'}
          clips={data.clips}
          onReopen={canEdit && video.can_reopen ? () => ask(reopenVideo(video.id).then(({ id }) => openDraft(id))) : undefined}
          asking={asking}
          share={canEdit ? <ShareVideo video={video} connected={data.posting} onPosted={pipeline.refresh} /> : null}
        />
      ))}

      {videos.length === 0 && making.length === 0 && failed.length === 0 && (
        <section className="card step-note">
          <p>There's no video yet. Render a draft to make one.</p>
          <PillLink to={withEvent('/staff/review')} variant="violet" size="sm">
            Go to Select
          </PillLink>
        </section>
      )}
    </>
  )
}

function VideoCard({
  video,
  title,
  clips,
  onReopen,
  asking,
  share,
}: {
  video: Video
  title: string
  clips: Clip[]
  onReopen?: () => void
  asking: boolean
  share: React.ReactNode
}) {
  const [copied, setCopied] = useState<'idle' | 'done' | 'failed'>('idle')
  const src = videoUrl(video.id)

  async function copyCaption() {
    try {
      await navigator.clipboard.writeText(video.caption)
      setCopied('done')
    } catch {
      setCopied('failed')
    }
  }

  return (
    <section className="card video-card" aria-label={title}>
      <video className="video-player" src={src} controls playsInline preload="metadata" />
      <div className="video-info">
        <h2 className="display display-m">{title}</h2>
        <dl className="video-facts">
          <dt>Length</dt>
          <dd>{formatLength(video.seconds)}</dd>
          <dt>Mood</dt>
          <dd className="video-mood">{video.mood}</dd>
          <dt>Made</dt>
          <dd>{new Date(video.created_at).toLocaleString()}</dd>
          {!video.synced && (
            <>
              <dt>Sync</dt>
              <dd>Made without a sync</dd>
            </>
          )}
        </dl>

        <div className="video-caption">
          <h3>Caption</h3>
          <p>{video.caption}</p>
          <div className="select-row">
            <Pill size="sm" variant="ghost" onClick={() => void copyCaption()}>
              {copied === 'done' ? 'Copied' : 'Copy caption'}
            </Pill>
            <span className="muted" role="status">
              {copied === 'done' && 'Caption copied.'}
              {copied === 'failed' && "Couldn't copy. Select the text and copy it by hand."}
            </span>
          </div>
        </div>

        <UsedClips video={video} clips={clips} />

        <div className="select-row">
          <a className="pill pill-primary" href={`${src}?download=true`} download>
            Download MP4
          </a>
          {onReopen && (
            <Pill variant="ghost" disabled={asking} onClick={onReopen}>
              Change the picks
            </Pill>
          )}
        </div>
        {share}
      </div>
    </section>
  )
}

function UsedClips({ video, clips }: { video: Video; clips: Clip[] }) {
  const seconds = new Map<string, number>()
  for (const s of video.segments) seconds.set(s.clip_id, (seconds.get(s.clip_id) ?? 0) + s.end - s.start)
  const used = clips
    .filter((clip) => seconds.has(clip.id))
    .sort((a, b) => seconds.get(b.id)! - seconds.get(a.id)!)
  return (
    <details className="video-used">
      <summary>Clips in this video ({used.length})</summary>
      {used.length === 0 ? (
        <p className="muted">No clip is listed for this video.</p>
      ) : (
        <ul className="video-used-list">
          {used.map((clip) => (
            <li key={clip.id} className="card">
              <span className="video-used-name">
                <strong title={clip.name}>{clip.name}</strong>
                <span className="muted">From {clip.from}</span>
              </span>
              <span className="chip chip-violet">{seconds.get(clip.id)!.toFixed(1)} s</span>
            </li>
          ))}
        </ul>
      )}
    </details>
  )
}
