export type EventInfo = {
  name: string
  hashtag: string
  open: boolean
  wrapped_enabled?: boolean
  consent: { version: string; text: string }
  limits: {
    extensions: string[]
    max_bytes: number
    min_seconds: number
    max_seconds: number
  }
}

export type Started = {
  clip_id: string
  token: string
  offset: number
  size: number
  chunk_size: number
}

export type Progress = {
  clip_id: string
  offset: number
  size: number
  status: 'uploading' | 'uploaded' | 'compressing' | 'compressed' | 'failed' | string
  failure_reason: string | null
  preview_bytes: number | null
  /** Only from getProgress: false when the server has no ffmpeg to make the copy. */
  can_compress?: boolean
}

/** An answer from the API. `message` is written to be shown to the fan as is. */
export class ApiError extends Error {
  status: number
  offset?: number

  constructor(status: number, body: unknown) {
    super(messageFrom(body) ?? `Something went wrong (${status}).`)
    this.status = status
    const detail = (body as { detail?: { offset?: unknown } } | null)?.detail
    if (typeof detail?.offset === 'number') this.offset = detail.offset
  }
}

/** The request never got an answer: no signal, or the server is down. */
export class NetworkError extends Error {}

function messageFrom(body: unknown): string | undefined {
  const detail = (body as { detail?: unknown } | null)?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    // FastAPI validation errors, for example a badly formed email.
    const first = detail[0] as { loc?: unknown[]; msg?: string } | undefined
    if (first?.loc?.includes('email')) return 'Enter a valid email address.'
    return first?.msg
  }
  if (detail && typeof (detail as { message?: unknown }).message === 'string') {
    return (detail as { message: string }).message
  }
  return undefined
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(url, init)
  } catch {
    throw new NetworkError()
  }
  const body: unknown = await res.json().catch(() => null)
  // Vite answers 502/504 when the API isn't running: treat that like no connection.
  if (res.status === 502 || res.status === 504) throw new NetworkError()
  if (!res.ok) throw new ApiError(res.status, body)
  return body as T
}

export function getEvent(hashtag: string): Promise<EventInfo> {
  return request(`/api/events/${encodeURIComponent(hashtag)}`)
}

export type UploadDetails = {
  handle: string
  getIdToken?: () => Promise<string>
  instagram_invite?: string
  consent: boolean
  consent_version: string
}

export function startUpload(
  hashtag: string,
  deviceId: string,
  file: File,
  durationSeconds: number | null,
  details: UploadDetails,
): Promise<Started> {
  const { getIdToken, ...fields } = details
  return getIdToken ? getIdToken().then(token => send(token)) : send()

  function send(token?: string) {
    return request<Started>(`/api/events/${encodeURIComponent(hashtag)}/clips`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...(token && { Authorization: `Bearer ${token}` }) },
      body: JSON.stringify({
        ...fields,
        handle_platform: 'instagram',
        device_id: deviceId,
        filename: file.name,
        size: file.size,
        duration_s: durationSeconds,
      }),
    })
  }
}

export function getProgress(clipId: string, token: string): Promise<Progress> {
  return request(`/api/clips/${clipId}/upload`, {
    headers: { Authorization: `Bearer ${token}` },
  })
}

/**
 * The compressed copy, as a blob. A <video> element can't send the token header, so
 * the copy is fetched first. It's small: about 1 Mbit/s of video.
 */
export async function getPreview(clipId: string, token: string): Promise<Blob> {
  let res: Response
  try {
    res = await fetch(`/api/clips/${clipId}/preview`, {
      headers: { Authorization: `Bearer ${token}` },
    })
  } catch {
    throw new NetworkError()
  }
  if (!res.ok) throw new ApiError(res.status, await res.json().catch(() => null))
  return res.blob()
}

/** Sends one chunk. XHR, not fetch, because fetch can't report upload progress. */
export function sendChunk(
  clipId: string,
  token: string,
  chunk: Blob,
  offset: number,
  onSent: (bytes: number) => void,
): Promise<Progress> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('PATCH', `/api/clips/${clipId}/upload`)
    xhr.setRequestHeader('Authorization', `Bearer ${token}`)
    xhr.setRequestHeader('Upload-Offset', String(offset))
    xhr.setRequestHeader('Content-Type', 'application/offset+octet-stream')
    xhr.timeout = 120_000
    xhr.upload.onprogress = (e) => onSent(e.loaded)
    xhr.onload = () => {
      let body: unknown = null
      try {
        body = JSON.parse(xhr.responseText)
      } catch {
        // Not JSON, handled below.
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as Progress)
      else if (xhr.status === 502 || xhr.status === 504) reject(new NetworkError())
      else reject(new ApiError(xhr.status, body))
    }
    xhr.onerror = () => reject(new NetworkError())
    xhr.ontimeout = () => reject(new NetworkError())
    xhr.send(chunk)
  })
}
