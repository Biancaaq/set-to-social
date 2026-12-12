export const uploadInviteKey = 'settosocial.instagram-invite'

export function readUploadInvite() {
  try {
    return sessionStorage.getItem(uploadInviteKey)
  } catch {
    return null
  }
}
