import { EVENT } from './demo/data'

/**
 * The event the site's "Upload clips" buttons lead to. Set VITE_UPLOAD_EVENT to the live
 * event's hashtag when building the site; without it, the demo event is used.
 */
export const UPLOAD_EVENT =
  (import.meta.env.VITE_UPLOAD_EVENT as string | undefined)?.trim().replace(/^#/, '') || EVENT.hashtag

export const uploadPath = `/e/${encodeURIComponent(UPLOAD_EVENT)}`
