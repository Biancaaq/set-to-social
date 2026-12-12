const KEY = 'settosocial.device'

/**
 * A random id kept in this browser. It identifies the fan to the API, for the clip
 * limit and for resuming an upload after the page closes, without asking for details.
 * It's built with getRandomValues because randomUUID only exists on HTTPS pages, and
 * phones testing on the local network reach the dev server over plain HTTP.
 */
export function getDeviceId(): string {
  try {
    const saved = localStorage.getItem(KEY)
    if (saved && /^[0-9a-f]{32}$/.test(saved)) return saved
  } catch {
    // Storage blocked, for example in some private modes: use an id for this visit.
  }
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  const id = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')
  try {
    localStorage.setItem(KEY, id)
  } catch {
    // See above.
  }
  return id
}
