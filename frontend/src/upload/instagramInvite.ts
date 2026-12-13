export const uploadInviteKey = 'settosocial.instagram-invite'

export function readUploadInvite() {
  try {
    return sessionStorage.getItem(uploadInviteKey) ?? incomingInvite
  } catch {
    return incomingInvite
  }
}

let incomingInvite: string | null = null

export function openInstagramUpload() {
  if (!/^\/signup\/?$/.test(location.pathname)) return
  const params = new URLSearchParams(location.search)
  const token = params.get('ig_token')
  const event = params.get('event')?.trim().replace(/^#/, '')
  const hashtag = event && /^[A-Za-z0-9_-]+$/.test(event) ? event : 'FestivalMainStage'
  if (token) {
    clearUploadInvite()
    if (token.length <= 2048) {
      incomingInvite = token
      try { sessionStorage.setItem(uploadInviteKey, token) } catch { /* Storage may be unavailable. */ }
    }
  }
  history.replaceState(history.state, '', '/e/' + encodeURIComponent(hashtag))
}

export function clearUploadInvite() {
  incomingInvite = null
  try { sessionStorage.removeItem(uploadInviteKey) } catch { /* Storage may be unavailable. */ }
}
