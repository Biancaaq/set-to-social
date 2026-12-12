import type { Clip, Dashboard, Draft, WorkState } from '../admin/api'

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

export const activeJobs = (data: Dashboard) => data.jobs.filter((job) => job.status !== 'failed')
export const failedJobs = (data: Dashboard) => data.jobs.filter((job) => job.status === 'failed')

const unfinished = (state: WorkState) => state === 'waiting' || state === 'running'

/** What the worker is doing about the drafts, in words, or null when there is nothing to say. */
export function preparationText({ sync, preparation }: Dashboard) {
  if (sync.state === 'running') return 'Syncing the clips…'
  if (preparation.state === 'running') return `${preparation.stage ?? 'Preparing the drafts'}…`
  if (unfinished(preparation.state)) return 'The drafts will be prepared on their own once all the clips are in.'
  if (preparation.state === 'failed') return `The drafts couldn't be prepared: ${preparation.error}`
  return null
}

/** True while something changes on its own, so the screens ask more often. */
export function isBusy(data: Dashboard) {
  const working = unfinished(data.sync.state) || unfinished(data.preparation.state)
  const posting = data.videos.some((v) => Object.values(v.posts).some((p) => p.status === 'posting'))
  return working || posting || activeJobs(data).length > 0 || data.clips.some(isProcessing)
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`

/** The state of each step, and what to do next. Sync runs by itself, so it is no step. Steps guide: none of them is ever locked. */
export function derivePipeline(data: Dashboard): { steps: Step[]; next: NextAction } {
  const c = countClips(data.clips)
  const { drafts, videos, preparation } = data
  const making = activeJobs(data)
  const failed = failedJobs(data)

  let upload: [StepState, string]
  if (c.processing > 0) upload = ['active', `${c.ready} ready · ${c.processing} processing`]
  else if (c.ready > 0) upload = ['done', plural(c.ready, 'clip') + (c.failed ? ` · ${c.failed} failed` : '')]
  else if (c.failed > 0) upload = ['attention', `${c.failed} failed`]
  else upload = ['todo', 'No clips yet']

  const rendered = videos.length > 0 || making.length > 0
  let select: [StepState, string]
  if (drafts.length) select = [rendered ? 'done' : 'active', `${plural(drafts.length, 'draft')} ready`]
  else if (unfinished(preparation.state)) select = ['active', preparation.stage ?? 'Preparing the drafts']
  else if (preparation.state === 'failed') select = ['attention', 'No drafts made']
  else if (rendered) select = ['done', 'Done']
  else select = ['todo', data.blocked ? 'Not ready yet' : 'No drafts']

  let final: [StepState, string]
  if (making.length > 1) final = ['active', `${making.length} videos being made`]
  else if (making.length) final = ['active', making[0].stage ?? 'Waiting to start']
  else if (failed.length) final = ['attention', `${failed.length} failed`]
  else if (videos.length) final = ['done', plural(videos.length, 'video')]
  else final = ['todo', 'No video yet']

  const steps: Step[] = (
    [
      ['upload', upload],
      ['select', select],
      ['video', final],
    ] as [StepId, [StepState, string]][]
  ).map(([id, [state, summary]]) => ({ id, label: LABELS[id], path: STEP_PATHS[id], state, summary }))

  const next = nextAction(data, c)
  // With nothing running, the step to do now is the active one.
  const target = steps.find((s) => s.id === next.step)
  const settled = steps.every((s) => s.state !== 'active')
  if (target && target.state === 'todo' && settled) target.state = 'active'
  return { steps, next }
}

function nextAction(data: Dashboard, c: ReturnType<typeof countClips>): NextAction {
  const go = (step: StepId, label: string, text: string): NextAction => ({ step, path: STEP_PATHS[step], label, text })
  const { drafts, videos, preparation } = data
  if (failedJobs(data).length) return go('video', 'See what happened', 'A video could not be made.')
  if (activeJobs(data).length) return go('video', 'Watch the progress', 'A video is being made.')
  if (drafts.length && !videos.length) {
    return go('select', 'Choose the segments', 'The drafts are ready. Change the picks, or render one as it is.')
  }
  if (videos.length) return go('video', 'Watch the videos', 'Ready to watch. You can also render another draft.')

  if (c.ready === 0) {
    return c.processing > 0
      ? go('upload', 'See the clips', 'Your clips are being processed.')
      : go('upload', 'Upload footage', 'There are no clips yet. Add some videos.')
  }
  if (unfinished(preparation.state)) return go('select', 'See how it is going', 'The drafts are being prepared.')
  if (preparation.state === 'failed') return go('select', 'See why', "The drafts couldn't be prepared.")
  if (data.blocked) return go('upload', 'Add more footage', data.blocked)
  return go('select', 'See the drafts', 'There are no drafts now. New footage brings new ones.')
}

/** 1:05 for 65 seconds. */
export function formatLength(seconds: number) {
  const s = Math.round(seconds)
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

/** What tells one draft from another. */
export function describeDraft(draft: Draft) {
  const chosen = draft.kept ? ` · ${draft.kept} of ${draft.slots} slots chosen` : ''
  return `${Math.round(draft.seconds)} s · ${draft.mood} · from ${formatLength(draft.at)} in the music${chosen}`
}

export const formatMB = (bytes: number) => `${(bytes / 1024 ** 2).toFixed(1)} MB`
