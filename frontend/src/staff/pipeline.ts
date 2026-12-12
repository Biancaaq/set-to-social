import type { Clip, Dashboard, Job } from '../admin/api'

export type StepId = 'upload' | 'sync' | 'select' | 'video'
/** todo: not started. active: in progress, or the one to do now. attention: needs a look. */
export type StepState = 'todo' | 'active' | 'done' | 'attention'

export type Step = {
  id: StepId
  label: string
  path: string
  state: StepState
  /** A few words with the count, for example "12 clips". */
  summary: string
}

export type NextAction = { step: StepId; path: string; label: string; text: string }

export const STEP_PATHS: Record<StepId, string> = {
  upload: '/staff/footage',
  sync: '/staff/sync',
  select: '/staff/review',
  video: '/staff/video',
}

const LABELS: Record<StepId, string> = { upload: 'Upload', sync: 'Sync', select: 'Select & Sync', video: 'Video' }

/** The event the address names, or '' when usePipeline still has to pick one. */
export const eventFromUrl = () => new URLSearchParams(window.location.search).get('event') ?? ''

/** A staff path that keeps the chosen event, so links between steps stay on it. */
export function withEvent(path: string, event = eventFromUrl()) {
  return event ? `${path}?event=${encodeURIComponent(event)}` : path
}

const PROCESSING = ['uploading', 'uploaded', 'compressing']

export const isProcessing = (clip: Clip) => PROCESSING.includes(clip.status)
/** Clips staff may have to deal with: they failed. */
export const needsLook = (clip: Clip) => clip.status === 'failed'

export function countClips(clips: Clip[]) {
  const processing = clips.filter(isProcessing).length
  const failed = clips.filter((c) => c.status === 'failed').length
  const unsynced = clips.filter((c) => c.status === 'unsynced').length
  return { total: clips.length, processing, failed, unsynced, ready: clips.length - processing - failed }
}

export type JobPhase = 'idle' | 'review' | 'picking' | 'rendering' | 'failed'

/**
 * Where the latest video job is. A manual or swipe job runs twice: first to find the
 * segments, then, once staff chose, to make the video.
 */
export function jobPhase(job: Job | null): JobPhase {
  if (!job) return 'idle'
  if (job.status === 'review') return 'review'
  if (job.status === 'failed') return 'failed'
  if (job.status === 'queued' || job.status === 'running') {
    return job.mode === 'auto' || job.planned ? 'rendering' : 'picking'
  }
  return 'idle'
}

/** True while something changes on its own, so the screens ask more often. */
export function isBusy(data: Dashboard) {
  const queued = data.job?.status === 'queued' || data.job?.status === 'running'
  return queued || data.sync.running || data.clips.some(isProcessing)
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`

/** The state of each step, and what to do next. Sync runs by itself, so it is no step. Steps guide: none of them is ever locked. */
export function derivePipeline(data: Dashboard): { steps: Step[]; next: NextAction } {
  const c = countClips(data.clips)
  const { job, video } = data
  const phase = jobPhase(job)

  let upload: [StepState, string]
  if (c.processing > 0) upload = ['active', `${c.ready} ready · ${c.processing} processing`]
  else if (c.ready > 0) upload = ['done', plural(c.ready, 'clip') + (c.failed ? ` · ${c.failed} failed` : '')]
  else if (c.failed > 0) upload = ['attention', `${c.failed} failed`]
  else upload = ['todo', 'No clips yet']

  let select: [StepState, string]
  if (phase === 'review') select = ['active', 'Choose the segments']
  else if (phase === 'picking') select = ['active', job?.stage ?? 'Finding the segments']
  else if (phase === 'failed') select = ['attention', 'It failed']
  else if (phase === 'rendering' || video) select = ['done', phase === 'rendering' ? 'Chosen' : 'Done']
  else select = ['todo', data.blocked ? 'Not ready yet' : 'Not started']

  let final: [StepState, string]
  if (phase === 'rendering') final = ['active', job?.stage ?? 'Waiting to start']
  else if (video) final = ['done', `${Math.round(video.seconds)} s video`]
  else final = ['todo', 'No video yet']

  const steps: Step[] = (
    [
      ['upload', upload],
      ['select', select],
      ['video', final],
    ] as [StepId, [StepState, string]][]
  ).map(([id, [state, summary]]) => ({ id, label: LABELS[id], path: STEP_PATHS[id], state, summary }))

  const next = nextAction(data, phase, c)
  // With nothing running, the step to do now is the active one.
  const target = steps.find((s) => s.id === next.step)
  const settled = steps.every((s) => s.state !== 'active')
  if (target && target.state === 'todo' && settled) target.state = 'active'
  return { steps, next }
}

function nextAction(data: Dashboard, phase: JobPhase, c: ReturnType<typeof countClips>): NextAction {
  const go = (step: StepId, label: string, text: string): NextAction => ({ step, path: STEP_PATHS[step], label, text })
  if (phase === 'failed') return go('select', 'Choose again', 'The last video could not be made.')
  if (phase === 'review') return go('select', 'Choose the segments', 'The segments are ready. Pick the ones that go in.')
  if (phase === 'picking') return go('select', 'See how it is going', 'The segments are being found.')
  if (phase === 'rendering') return go('video', 'Watch the progress', 'The video is being made.')

  if (c.ready === 0) {
    return c.processing > 0
      ? go('upload', 'See the clips', 'Your clips are being processed.')
      : go('upload', 'Upload footage', 'There are no clips yet. Add some videos.')
  }
  if (!data.video) {
    return data.blocked
      ? go('upload', 'Add more footage', data.blocked)
      : go('select', 'Choose the segments', 'Swipe, pick from a list, or let it choose.')
  }
  return go('video', 'Watch the video', 'It is ready. You can also make another.')
}

/** 1:05 for 65 seconds. */
export function formatLength(seconds: number) {
  const s = Math.round(seconds)
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

export const formatMB = (bytes: number) => `${(bytes / 1024 ** 2).toFixed(1)} MB`
