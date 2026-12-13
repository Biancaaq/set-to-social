import { signOut } from '@firebase/auth'
import { auth } from '../firebase'

export type Clip = {
  id: string
  name: string
  from: string
  size: number
  duration_s: number | null
  status: 'uploading' | 'uploaded' | 'compressing' | 'compressed' | 'failed' | string
  failure_reason: string | null
  created_at: string
  has_preview: boolean
  /** Seconds of this clip in the video shown, null if it isn't in it. */
  used_seconds: number | null
}

export type Video = {
  id: number
  created_at: string
  caption: string
  seconds: number
  mood: string
  synced: boolean
  /** The stretches of clips it is made of, in seconds into the video. */
  segments: { clip_id: string; start: number; end: number }[]
  /** Its segments are saved, so it can be copied to a new draft. */
  can_reopen: boolean
  /** The last attempt to post it to each platform. */
  posts: Partial<Record<Platform, Post>>
}

export type Platform = 'instagram' | 'tiktok'
export type Post = { status: 'posting' | 'done' | 'failed'; error: string | null; url: string | null }
export type Editor = 'premiere' | 'davinci'

/** A video prepared for staff: its segments are chosen or ready to be. */
export type Draft = {
  id: number
  /** Where in the music it starts, and how long it is. */
  at: number
  seconds: number
  mood: string
  slots: number
  /** Slots staff chose a segment for. */
  kept: number
}

/** A video staff asked for that isn't finished. */
export type Job = {
  id: number
  status: 'queued' | 'running' | 'failed'
  stage: string | null
  error: string | null
  /** A failed video whose segments and choices are still saved. */
  can_retry: boolean
}

/** Work the server does by itself. idle: nothing to do. waiting: it will start on its own. */
export type WorkState = 'idle' | 'waiting' | 'running' | 'done' | 'failed'

export type SyncSummary = {
  state: WorkState
  done: number
  total: number
  error: string | null
  has_reference: boolean
  /** null: never run. */
  generated_at: string | null
  /** Clips with status 'synced'. */
  placed: number
  /** Clips with status 'unsynced'. */
  unsynced: number
  /** Processed clips the last sync hasn't seen. */
  pending: number
}

export type Dashboard = {
  event: { name: string; hashtag: string }
  /** false: the background worker isn't running, so everything waits. */
  worker: { running: boolean }
  sync_available: boolean
  sync: SyncSummary
  /** The finding of the drafts. */
  preparation: { state: WorkState; stage: string | null; error: string | null }
  drafts: Draft[]
  /** Newest first. */
  videos: Video[]
  /** Which platforms the server has an account for. */
  posting: Record<Platform, boolean>
  jobs: Job[]
  /** Why no drafts can be made now, or null if they can. */
  blocked: string | null
  clips: Clip[]
}

export type EventName = { name: string; hashtag: string }

type WrappedScheduleStatus = {
  cutoff: number | null; published: boolean; generating: boolean; recognition_enabled: boolean
}

export function getWrappedSchedule(hashtag: string, signal?: AbortSignal) {
  return request<WrappedScheduleStatus>(
    `/events/${encodeURIComponent(hashtag)}?view=wrapped`, { signal },
  )
}

export function generateWrappedNow(hashtag: string) {
  return request<WrappedScheduleStatus>(`/events/${encodeURIComponent(hashtag)}?view=wrapped`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action: 'generate_now' }),
  })
}

export function setWrappedSchedule(hashtag: string, endsAt: string, timezone: string, cutoff: string) {
  return request<{ cutoff: string }>(`/events/${encodeURIComponent(hashtag)}?view=wrapped`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ends_at: endsAt, timezone, cutoff: cutoff || null }),
  })
}

export class AdminError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(`/api/admin${url}`, init)
  } catch {
    throw new AdminError(0, "Can't reach the server.")
  }
  const body = (await res.json().catch(() => null)) as { detail?: string | { message?: string } } | null
  if (!res.ok) throw new AdminError(res.status, (typeof body?.detail === 'string' ? body.detail : body?.detail?.message) ?? `Something went wrong (${res.status}).`)
  return body as T
}

export type InvitedRole = 'user' | 'admin'
export type StaffSession = {
  email: string
  role: 'viewer' | InvitedRole | 'owner'
  can_edit: boolean
  can_manage_access: boolean
}
export type LiveEvent = { name: string; hashtag: string; received: number; ready: number }

export const startSession = (idToken: string, signal?: AbortSignal) =>
  request<StaffSession>('/session', {
    method: 'POST',
    headers: { Authorization: `Bearer ${idToken}` },
    signal,
  })
export const probeSession = (signal?: AbortSignal) =>
  request<StaffSession>('/session', { signal }).catch(() => null)

export async function getSession(signal?: AbortSignal): Promise<StaffSession> {
  // The dev server is up before the API, so keep asking for a while when nothing answers.
  for (let tries = 0; ; tries++) {
    try {
      return await request<StaffSession>('/session', { signal })
    } catch (e) {
      const starting = e instanceof AdminError && (e.status === 0 || e.status >= 500)
      if (!starting || signal?.aborted || tries >= 30) throw e
    }
    await new Promise((resolve) => window.setTimeout(resolve, 1000))
  }
}
export async function signOutOrganizer() {
  if (!auth) return
  try { await request('/logout', { method: 'POST' }) }
  finally { await signOut(auth) }
}
export const getOverview = (signal?: AbortSignal) =>
  request<{ events: LiveEvent[] }>('/overview', { signal })
export type MemberAction = 'grant' | 'suspend' | 'restore' | 'remove'
export type AccessMember = { email: string; role: InvitedRole; status: 'active' | 'suspended' }
export type AccessUpdate = { email: string; role: InvitedRole; status: AccessMember['status'] | 'removed' }
export type AccessRoster = { owners: string[]; people: AccessMember[] }
export const getAccessRoster = (signal?: AbortSignal) => request<AccessRoster>('/access', { signal })
export const changeAccess = (email: string, action: MemberAction, role?: InvitedRole) =>
  request<AccessUpdate>('/access', json('POST', { email, action, role }))
export const getEvents = (signal?: AbortSignal) => request<EventName[]>('/events', { signal })

export const getDashboard = (hashtag: string, signal?: AbortSignal) =>
  request<Dashboard>(`/events/${encodeURIComponent(hashtag)}`, { signal })

export type Decision = 'keep' | 'reject' | null

/** One camera that could film one slot of the video. */
export type Segment = {
  id: number
  clip_id: string
  from: string
  /** Where it is in its clip, in seconds, for previews. */
  clip_start: number
  clip_end: number
  score: number
  reasons: string[]
  /** The camera the automatic edit would use. */
  suggested: boolean
  decision: Decision
}

/** A stretch between two cuts: the video takes exactly one of its segments. */
export type Slot = {
  slot: number
  /** Seconds into the video, and how long the slot lasts. */
  at: number
  length: number
  candidates: Segment[]
}

/** How the video looks: a template and the small edits on top of it. */
export type Style = {
  template: string
  /** null: the template's own title. Empty: none. */
  title: string | null
  intensity: number
  look: string | null
  /** Slot (from 0) -> how it begins, instead of the template's choice. */
  transitions: Record<number, string>
}

export type Review = {
  id: number
  seconds: number
  needed: number
  style: Style
  templates: { id: string; name: string; description: string }[]
  suggestion: { template: string; reason: string }
  slots: Slot[]
}

export const getReview = (id: number) => request<Review>(`/renders/${id}/review`)

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

/** Saves some decisions (segment id -> decision) right away, so a reload keeps them. */
export const saveSelection = (id: number, decisions: Record<number, Decision>) =>
  request(`/renders/${id}/selection`, json('PUT', { decisions }))

/** Saves the look of a draft. The cuts and the chosen segments stay. */
export const saveStyle = (id: number, style: Style) => request(`/renders/${id}/style`, json('PUT', style))

/** Queues the video, made from the saved decisions and the suggested picks. */
export const finishSelection = (id: number) => request(`/renders/${id}/finish`, json('POST', {}))

/** Discards a draft, or a video that failed. */
export const cancelReview = (id: number) => request(`/renders/${id}/cancel`, { method: 'POST' })

export const previewUrl = (clipId: string) => `/api/admin/clips/${clipId}/preview`

export const videoUrl = (id: number) => `/api/admin/renders/${id}/video`

export const postVideo = (id: number, platform: Platform) => request(`/renders/${id}/post`, json('POST', { platform }))

/** A zip with the video's timeline and media. */
export const exportUrl = (id: number, editor: Editor) => `/api/admin/renders/${id}/export?target=${editor}`

/** A new draft with a finished video's segments and choices. */
export const reopenVideo = (id: number) => request<{ id: number }>(`/renders/${id}/reopen`, { method: 'POST' })

/** Takes a failed video back to choosing, keeping the decisions. */
export const retrySelection = (id: number) => request(`/renders/${id}/retry`, { method: 'POST' })
