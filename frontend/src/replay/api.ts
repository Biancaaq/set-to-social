/** One phone's footage of a stretch of the night. */
export type Camera = {
  id: string
  /** 1, 2, 3... in the order the cameras start within their group. */
  camera: number
  /** The fan's handle, when they gave one. */
  credit: string | null
  duration: number
  /** Where the clip starts on its group's timeline, in seconds. */
  offset: number
  /** Timeline seconds per clip second: recorder clock drift. */
  rate: number
  /** Staff's correction in seconds. */
  nudge: number
  confidence: number
}

/** Footage that shares one clock. Songs are stretches of a group's timeline. */
export type Group = { id: number; started_at: number | null; duration: number; clips: Camera[] }

export type Song = {
  id: number
  group: number
  start: number
  end: number
  artist: string | null
  title: string | null
}

export type Concert = {
  event: { name: string; hashtag: string }
  groups: Group[]
  /** In the order they are played. */
  segments: Song[]
  /** The dashboard: artists in the order they first play, with their songs' ids. */
  artists: { name: string | null; songs: number[] }[]
}

export type ConcertCard = {
  name: string
  hashtag: string
  artists: string[]
  songs: number
  cameras: number
  duration: number
}

export const videoUrl = (clipId: string) => `/api/replay/clips/${clipId}/video`

async function read<T>(url: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(url, init)
  } catch {
    throw new Error('The server is not answering. Try again in a moment.')
  }
  if (res.status === 404) throw new NotFound()
  if (!res.ok) throw new Error(await message(res))
  return (await res.json()) as T
}

export class NotFound extends Error {
  constructor() {
    super("We couldn't find this replay.")
  }
}

export async function message(res: Response): Promise<string> {
  const body = (await res.json().catch(() => null)) as { detail?: unknown } | null
  const detail = body?.detail
  if (res.status === 401) return 'Sign in as staff first, then come back to this page.'
  if (typeof detail === 'string') return detail
  const text = (detail as { message?: unknown } | undefined)?.message
  return typeof text === 'string' ? text : `Something went wrong (${res.status}).`
}

export const listConcerts = () => read<ConcertCard[]>('/api/replay/events')
export const getConcert = (hashtag: string) => read<Concert>(`/api/replay/events/${encodeURIComponent(hashtag)}`)
