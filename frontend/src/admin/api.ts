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
}

/** auto: made without staff. manual and mix stop for staff to choose the segments. */
export type Mode = 'auto' | 'manual' | 'mix'

export type Job = {
  id: number
  /** review: the segments are ready and the video waits for staff to choose. */
  status: 'queued' | 'running' | 'review' | 'done' | 'failed' | 'cancelled'
  stage: string | null
  error: string | null
  mode: Mode
  /** The segments to choose from were found, so a running job is making the video. */
  planned: boolean
  /** A failed manual or mix video whose segments and choices are still saved. */
  can_retry: boolean
}

export type SyncSummary = {
  running: boolean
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
  sync_available: boolean
  sync: SyncSummary
  video: Video | null
  job: Job | null
  /** Why a video can't be requested now, or null if it can. */
  blocked: string | null
  clips: Clip[]
}

export type EventName = { name: string; hashtag: string }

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

export const getDashboard = (hashtag: string) =>
  request<Dashboard>(`/events/${encodeURIComponent(hashtag)}`)

export const requestVideo = (hashtag: string, mode: Mode = 'auto') =>
  request(`/events/${encodeURIComponent(hashtag)}/renders`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ mode }),
  })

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

export type Review = {
  id: number
  mode: Mode
  seconds: number
  needed: number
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

/** Makes the video from the saved decisions. */
export const finishSelection = (id: number) => request(`/renders/${id}/finish`, json('POST', {}))

export const cancelReview = (id: number) => request(`/renders/${id}/cancel`, { method: 'POST' })

export const previewUrl = (clipId: string) => `/api/admin/clips/${clipId}/preview`

export const videoUrl = (id: number) => `/api/admin/renders/${id}/video`

/** Takes a failed video back to choosing, keeping the decisions. */
export const retrySelection = (id: number) => request(`/renders/${id}/retry`, { method: 'POST' })
