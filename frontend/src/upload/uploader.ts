import type { UploadDetails } from './api'
import {
  ApiError,
  type EventInfo,
  NetworkError,
  type Progress,
  getProgress,
  sendChunk,
  startUpload,
} from './api'

export type Phase = 'uploading' | 'reconnecting' | 'offline'

/** Reads a video's length in the browser. Null when the browser can't play the file. */
export function readDuration(file: File): Promise<number | null> {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(file)
    const video = document.createElement('video')
    let settled = false
    const done = (seconds: number | null) => {
      if (settled) return
      settled = true
      URL.revokeObjectURL(url)
      video.removeAttribute('src')
      resolve(seconds)
    }
    video.preload = 'metadata'
    video.muted = true
    video.onloadedmetadata = () =>
      done(Number.isFinite(video.duration) ? video.duration : null)
    video.onerror = () => done(null)
    window.setTimeout(() => done(null), 10_000)
    video.src = url
  })
}

/** The reason a file breaks a limit, or null if it can be sent. */
export function checkFile(
  file: File,
  seconds: number | null,
  limits: EventInfo['limits'],
): string | null {
  const ext = file.name.slice(file.name.lastIndexOf('.')).toLowerCase()
  if (!limits.extensions.includes(ext)) return 'Only MP4 and MOV videos can be uploaded.'
  if (file.size === 0) return 'This file is empty.'
  if (file.size > limits.max_bytes) {
    return `This file is ${formatBytes(file.size)}. The limit is ${formatBytes(limits.max_bytes)} per clip.`
  }
  if (seconds !== null && seconds < limits.min_seconds - 0.1) {
    return `This video is ${seconds.toFixed(1)} seconds long. Clips must be at least ${limits.min_seconds} seconds.`
  }
  if (seconds !== null && seconds > limits.max_seconds + 0.5) {
    return `This video is ${formatDuration(seconds)} long. Clips can be at most ${limits.max_seconds / 60} minutes.`
  }
  return null
}

export function formatBytes(n: number): string {
  if (n >= 1024 ** 3) return `${(n / 1024 ** 3).toFixed(1)} GB`
  if (n >= 1024 ** 2) return `${Math.round(n / 1024 ** 2)} MB`
  return `${Math.max(1, Math.round(n / 1024))} KB`
}

export function formatDuration(seconds: number): string {
  const m = Math.floor(seconds / 60)
  const s = Math.round(seconds % 60)
  return m ? `${m} min ${s} s` : `${s} s`
}

/** Resolves when the browser says it's back online, or after `ms`, whichever is first. */
function waitForSignal(ms: number): Promise<void> {
  return new Promise((resolve) => {
    const finish = () => {
      window.removeEventListener('online', finish)
      window.clearTimeout(timer)
      resolve()
    }
    const timer = window.setTimeout(finish, ms)
    window.addEventListener('online', finish)
  })
}

/**
 * Uploads one file in chunks and keeps going through dropped connections (spec I-5).
 * Only an answer from the server that rules the file out ends it early: losing
 * signal just waits and continues from the last byte the server has.
 */
export async function uploadFile(
  hashtag: string,
  deviceId: string,
  file: File,
  seconds: number | null,
  details: UploadDetails,
  onProgress: (sentBytes: number, phase: Phase) => void,
): Promise<Progress & { token: string }> {
  let started
  for (let attempt = 0; ; attempt++) {
    try {
      started = await startUpload(hashtag, deviceId, file, seconds, details)
      break
    } catch (e) {
      if (!(e instanceof NetworkError)) throw e
      onProgress(0, navigator.onLine ? 'reconnecting' : 'offline')
      await waitForSignal(backoff(attempt))
    }
  }

  const { clip_id: clipId, token, chunk_size: chunkSize } = started
  let offset = started.offset
  let attempt = 0

  while (true) {
    if (!navigator.onLine) {
      onProgress(offset, 'offline')
      await waitForSignal(30_000)
      continue
    }
    try {
      onProgress(offset, 'uploading')
      const chunk = file.slice(offset, offset + chunkSize)
      const result = await sendChunk(clipId, token, chunk, offset, (sent) =>
        onProgress(offset + sent, 'uploading'),
      )
      if (result.status !== 'uploading') return { ...result, token }
      offset = result.offset
      attempt = 0
    } catch (e) {
      if (e instanceof ApiError && e.status === 409 && e.offset !== undefined) {
        offset = e.offset // The server has a different amount: carry on from there.
        continue
      }
      // 409 without an offset means another request for this clip is still open.
      const retryable =
        e instanceof NetworkError || (e instanceof ApiError && (e.status === 409 || e.status >= 500))
      if (!retryable) throw e

      onProgress(offset, navigator.onLine ? 'reconnecting' : 'offline')
      await waitForSignal(backoff(attempt++))
      try {
        const status = await getProgress(clipId, token)
        if (status.status !== 'uploading') return { ...status, token }
        offset = status.offset
      } catch {
        // Still no connection. The loop tries again.
      }
    }
  }
}

function backoff(attempt: number): number {
  return Math.min(1000 * 2 ** attempt, 15_000)
}
