export type SyncClip = {
  id: string
  name: string
  duration: number
  /** Where the clip starts on its group's timeline, in seconds. */
  offset: number
  /** Timeline seconds per clip second: recorder clock drift. */
  rate: number
  confidence: number
}

export type SyncGroup = {
  id: number
  /** The clip whose sound is the timeline's reference. */
  reference: string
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
}

const base = (hashtag: string) => `/api/sync/events/${encodeURIComponent(hashtag)}`

export const previewUrl = (clipId: string) => `/api/sync/clips/${clipId}/preview`

/** The API didn't answer: it is still starting, or down. Worth trying again. */
export class Unreachable extends Error {}

async function failure(res: Response): Promise<Error> {
  const body = (await res.json().catch(() => null)) as { detail?: unknown } | null
  const detail = body?.detail
  // While the API starts, the dev server's proxy answers with a bare 5xx.
  if (res.status >= 500 && detail === undefined) return new Unreachable('The server is not answering.')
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
