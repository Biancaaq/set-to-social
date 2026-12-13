// Browser convenience only: this is not authentication or consent for a new file.
export type Credit = { handle: string; version: string; text: string }

export function uploadCreditKey(staff: string | undefined, uploader: string | undefined, event: string) {
  return staff && uploader ? 'settosocial.staff-upload-credit.v1:' + JSON.stringify([staff, uploader, event]) : null
}

export function rememberedCredit(key: string | null): Credit | undefined {
  if (!key) return
  try {
    const value = JSON.parse(localStorage.getItem(key) ?? 'null') as Partial<Credit> | null
    if (value && typeof value.handle === 'string' && /^@?[A-Za-z0-9._]{1,30}$/.test(value.handle) &&
        typeof value.version === 'string' && typeof value.text === 'string') {
      return { handle: value.handle, version: value.version, text: value.text }
    }
  } catch { /* Storage is optional. */ }
}

export function saveCredit(key: string, value: Credit) {
  try { localStorage.setItem(key, JSON.stringify(value)) } catch { /* Storage is optional. */ }
}
