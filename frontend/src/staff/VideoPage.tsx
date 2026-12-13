import { useContext, useState } from 'react'
import { cancelReview, type Clip, type Dashboard, reopenVideo, retrySelection, type Video, videoUrl } from '../admin/api'
import { navigate } from '../ui/navigation'
import { Pill, PillLink } from '../ui/Pill'
import { PhonePreview } from './PhonePreview'
import { SegmentedTabs } from '../ui/SegmentedTabs'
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
  const [picked, setPicked] = useState<number>()
  const { videos } = data
  // The newest one, unless another was picked.
  const video = videos.find((v) => v.id === picked) ?? videos.at(0)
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

      {videos.length > 1 && (
        <div className="video-picker">
          <SegmentedTabs
            tabs={videos.map((other, i) => ({ id: String(other.id), label: `Video ${videos.length - i}` }))}
            value={String(video?.id)}
            onChange={(id) => setPicked(Number(id))}
            label="Videos"
            idPrefix="video"
          />
        </div>
      )}

      {video && (
        <div id="video-panel">
        <VideoStage
          key={video.id}
          video={video}
          account={data.event.hashtag}
          clips={data.clips}
          onReopen={canEdit && video.can_reopen ? () => ask(reopenVideo(video.id).then(({ id }) => openDraft(id))) : undefined}
          asking={asking}
          // The drafts left to choose from, or else more footage, which brings new ones.
          another={canEdit ? withEvent(data.drafts.length ? '/staff/review' : '/staff/footage') : undefined}
          canPost={canEdit && (data.posting.tiktok || data.posting.instagram)}
          share={(actions) =>
            canEdit ? (
              <ShareVideo video={video} connected={data.posting} onPosted={pipeline.refresh}>
                {actions}
              </ShareVideo>
            ) : (
              <div className="select-row">{actions}</div>
            )
          }
        />
        </div>
      )}

      {videos.length === 0 && making.length === 0 && failed.length === 0 && (
        <section className="card step-note">
          <p>There's no video yet. Render a draft to make one.</p>
          <PillLink to={withEvent('/staff/review')} variant="violet" size="sm">
            Choose shots
          </PillLink>
        </section>
      )}
    </>
  )
}

function VideoStage({
  video,
  account,
  clips,
  onReopen,
  asking,
  another,
  canPost,
  share,
}: {
  video: Video
  account: string
  clips: Clip[]
  onReopen?: () => void
  asking: boolean
  /** Where the next video is started, for those who may. */
  another?: string
  canPost: boolean
  /** The row of actions, with posting and export added for those who may. */
  share: (actions: React.ReactNode) => React.ReactNode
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
    <section className="video-stage" aria-label="The video">
      <PhonePreview src={src} account={account} caption={video.caption} />
      <div className="video-side">
        <div>
          <h2 className="display display-m">Ready to post</h2>
          <p className="muted">
            {formatLength(video.seconds)} · <span className="video-mood">{video.mood}</span> ·{' '}
            {new Date(video.created_at).toLocaleString()}
            {!video.synced && ' · made without a sync'}
          </p>
        </div>

        {share(
          <>
            <a className={`pill ${canPost ? 'pill-ghost' : 'pill-primary'}`} href={`${src}?download=true`} download>
              Download
            </a>
            <Pill variant="ghost" onClick={() => void copyCaption()}>
              {copied === 'done' ? 'Caption copied' : 'Copy caption'}
            </Pill>
          </>,
        )}
        <p className="sr-only" role="status">
          {copied === 'done' && 'Caption copied.'}
        </p>
        {copied === 'failed' && (
          <p className="select-error" role="alert">
            Couldn't copy. Select this text and copy it by hand: {video.caption}
          </p>
        )}

        <UsedClips video={video} clips={clips} />
        {another && (
          <div className="select-row">
            <PillLink to={another} variant="violet">
              New video
            </PillLink>
            {onReopen && (
              <button type="button" className="text-button" disabled={asking} onClick={onReopen}>
                Change the picks
              </button>
            )}
          </div>
        )}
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
