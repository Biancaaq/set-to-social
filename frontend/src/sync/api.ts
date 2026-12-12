export type SyncClip = {
  id: string
  name: string
  duration: number
  /** Where the clip starts on its group's timeline, in seconds. */
  offset: number
  /** Timeline seconds per clip second: recorder clock drift. */
  rate: number
  confidence: number
  /** Staff's correction in seconds, saved on the server. */
  nudge: number
}

export type SyncGroup = {
  id: number
  /** The clip whose sound is the reference, or null when the soundboard recording is. */
  reference: string | null
  /** Seconds on the reference's timeline where the first clip starts. */
  origin: number
  /** Seconds on the reference's timeline where the last clip ends. */
  duration: number
  clips: SyncClip[]
}

export type SyncLink = {
  a: string
  b: string
  offset: number
  windows: number
  confidence: number
}

export type SyncReport = {
  generated_at: string
  /** What the clips were matched to. */
  mode: 'clips' | 'soundboard'
  groups: SyncGroup[]
  unsynced: { id: string; name: string; duration: number; reason: string | null }[]
  links: SyncLink[]
  conflicts: string[]
}

export type SyncStatus = {
  running: boolean
  done: number
  total: number
  error: string | null
  /** A soundboard recording is stored, so the next sync matches clips to it. */
  has_reference: boolean
}

const base = (hashtag: string) => `/api/admin/sync/events/${encodeURIComponent(hashtag)}`

export const previewUrl = (clipId: string) => `/api/admin/sync/clips/${clipId}/preview`

/** The API didn't answer: it is still starting, or down. Worth trying again. */
export class Unreachable extends Error {}

export const SIGN_IN_MESSAGE = 'Sign in as staff first, then come back to this page.'

async function failure(res: Response): Promise<Error> {
  const body = (await res.json().catch(() => null)) as { detail?: unknown } | null
  const detail = body?.detail
  // While the API starts, the dev server's proxy answers with a bare 5xx.
  if (res.status >= 500 && detail === undefined) return new Unreachable('The server is not answering.')
  if (res.status === 401) return new Error(SIGN_IN_MESSAGE)
  if (typeof detail === 'string') return new Error(detail)
  const message = (detail as { message?: unknown } | undefined)?.message
  return new Error(typeof message === 'string' ? message : `Something went wrong (${res.status}).`)
}

async function send(url: string, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(url, init)
  } catch {
    throw new Unreachable('The server is not answering.')
  }
}

/** The saved result, or null when sync has not been run yet. */
export async function getResults(hashtag: string): Promise<SyncReport | null> {
  const res = await send(`${base(hashtag)}/results`)
  if (res.status === 404) return null
  if (!res.ok) throw await failure(res)
  return (await res.json()) as SyncReport
}

export async function getStatus(hashtag: string): Promise<SyncStatus> {
  const res = await send(`${base(hashtag)}/status`)
  if (!res.ok) throw await failure(res)
  return (await res.json()) as SyncStatus
}

export async function runSync(hashtag: string): Promise<SyncStatus> {
  const res = await send(`${base(hashtag)}/run`, { method: 'POST' })
  if (!res.ok) throw await failure(res)
  return (await res.json()) as SyncStatus
}

/** Saves staff's correction for a clip, in whole milliseconds, up to 200 either way. */
export async function saveNudge(clipId: string, ms: number): Promise<void> {
  const res = await send(`/api/admin/sync/clips/${clipId}/nudge`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ nudge_ms: ms }),
  })
  if (!res.ok) throw await failure(res)
}

export async function uploadReference(hashtag: string, file: File): Promise<void> {
  const res = await send(`${base(hashtag)}/reference`, { method: 'PUT', body: file })
  if (!res.ok) throw await failure(res)
}

export async function deleteReference(hashtag: string): Promise<void> {
  const res = await send(`${base(hashtag)}/reference`, { method: 'DELETE' })
  if (!res.ok) throw await failure(res)
}

/** Writes event.json for the edit pipeline and returns how to run it. */
export async function exportGroup(hashtag: string, groupId: number): Promise<{ event_json: string; command: string }> {
  const res = await send(`${base(hashtag)}/groups/${groupId}/export`, { method: 'POST' })
  if (!res.ok) throw await failure(res)
  return (await res.json()) as { event_json: string; command: string }
}
