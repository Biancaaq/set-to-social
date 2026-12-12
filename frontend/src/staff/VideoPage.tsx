import { useContext, useState } from 'react'
import { type Clip, type Dashboard, type Video, videoUrl } from '../admin/api'
import { Pill, PillLink } from '../ui/Pill'
import { formatLength, withEvent } from './pipeline'
import { StaffGate } from './StaffGate'
import { StaffShell } from './StaffShell'
import { canEditPipeline, StaffAccessContext } from './staffAccessContext'
import { usePipeline } from './usePipeline'

/** The Video step: progress while it's made, then the video, its caption and the clips in it. */
export default function VideoPage() {
  const pipeline = usePipeline()
  const canEdit = canEditPipeline(useContext(StaffAccessContext))
  return (
    <StaffShell
      title="Video"
      intro="The finished video, its caption, and the clips it was made from."
      pipeline={pipeline}
      step="video"
    >
      <StaffGate pipeline={pipeline}>{(data) => <VideoBody data={data} canEdit={canEdit} />}</StaffGate>
    </StaffShell>
  )
}

function VideoBody({ data, canEdit }: { data: Dashboard; canEdit: boolean }) {
  const { job, video } = data
  const making = job?.status === 'queued' || job?.status === 'running'
  const select = withEvent('/staff/review')

  return (
    <>
      {making && (
        <section className="card step-note" aria-labelledby="making-title">
          <h2 id="making-title" className="display display-m">
            {video ? 'Making a new video' : 'Making the video'}
          </h2>
          <p role="status">
            <span className="spinner" aria-hidden /> {job?.stage ?? 'Waiting to start'}…
          </p>
        </section>
      )}

      {job?.status === 'review' && (
        <section className="card step-note">
          <p>Your segments are ready and waiting for your choice.</p>
          <PillLink to={select} variant="violet" size="sm">
            Choose the segments
          </PillLink>
        </section>
      )}

      {job?.status === 'failed' && (
        <section className="card step-note">
          <p role="alert">{job.error ?? 'The video could not be made.'}</p>
          <PillLink to={select} variant="violet" size="sm">
            Back to Select
          </PillLink>
        </section>
      )}

      {/* While a new one is made, only its progress shows. */}
      {making ? null : video ? (
        <>
          <VideoCard key={video.id} video={video} canEdit={canEdit} />
          <UsedClips clips={data.clips} />
        </>
      ) : (
        job?.status !== 'review' && (
          <section className="card step-note">
            <p>There's no video yet. Choose the segments to make one.</p>
            <PillLink to={select} variant="violet" size="sm">
              Go to Select
            </PillLink>
          </section>
        )
      )}
    </>
  )
}

function VideoCard({ video, canEdit }: { video: Video; canEdit: boolean }) {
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
    <section className="card video-card" aria-labelledby="video-title">
      <video className="video-player" src={src} controls playsInline preload="metadata" />
      <div className="video-info">
        <h2 id="video-title" className="display display-m">
          Your video
        </h2>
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
          <h3 id="caption-title">Caption</h3>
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

        <div className="select-row">
          <a className="pill pill-primary" href={`${src}?download=true`} download>
            Download MP4
          </a>
          {/* Posting is not wired up yet. */}
          <Pill variant="ghost" disabled title="Coming soon">Post to TikTok</Pill>
          <Pill variant="ghost" disabled title="Coming soon">Post to IG</Pill>
          {canEdit && (
            <PillLink to={withEvent('/staff/review')} variant="ghost">
              Make another
            </PillLink>
          )}
        </div>
      </div>
    </section>
  )
}

function UsedClips({ clips }: { clips: Clip[] }) {
  const used = clips
    .filter((clip) => clip.used_seconds !== null)
    .sort((a, b) => (b.used_seconds ?? 0) - (a.used_seconds ?? 0))
  return (
    <section aria-labelledby="used-title" className="video-used">
      <h2 id="used-title" className="display display-m">
        Clips in this video <span className="muted">({used.length})</span>
      </h2>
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
              <span className="chip chip-violet">{clip.used_seconds?.toFixed(1)} s</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
