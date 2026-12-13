import { message } from './api'

export type StaffSong = {
  id: number
  group: number
  start: number
  end: number
  artist: string | null
  title: string | null
  source: 'recognized' | 'staff' | 'unknown'
}

export type ReplayOverview = {
  published: boolean
  has_sync: boolean
  /** A recognition service is set up on the server. */
  can_recognize: boolean
  job: { running: boolean; done: number; total: number; error: string | null }
  groups: { id: number; duration: number; cameras: number }[]
  segments: StaffSong[]
}

export type SongBody = { group: number; start: number; end: number; artist: string; title: string }

const base = (hashtag: string) => `/api/admin/replay/events/${encodeURIComponent(hashtag)}`

async function call(url: string, init?: RequestInit): Promise<Response> {
  let res: Response
  try {
    res = await fetch(url, init)
  } catch {
    throw new Error('The server is not answering.')
  }
  if (!res.ok) throw new Error(await message(res))
  return res
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

export const getOverview = async (hashtag: string) => (await call(base(hashtag))).json() as Promise<ReplayOverview>
export const buildLineup = async (hashtag: string) => void (await call(`${base(hashtag)}/build`, { method: 'POST' }))
export const setPublished = async (hashtag: string, published: boolean) =>
  void (await call(`${base(hashtag)}/published`, json('PUT', { published })))
export const addSong = async (hashtag: string, body: SongBody) => void (await call(`${base(hashtag)}/segments`, json('POST', body)))
export const saveSong = async (id: number, body: SongBody) =>
  void (await call(`/api/admin/replay/segments/${id}`, json('PUT', body)))
export const deleteSong = async (id: number) => void (await call(`/api/admin/replay/segments/${id}`, { method: 'DELETE' }))
