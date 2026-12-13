import type { StaffSession } from '../admin/api'

type Account = { email: string | null; getIdToken(): Promise<string> }

export async function openStaffSession(
  account: Account,
  probe: Promise<StaffSession | null>,
  start: (token: string) => Promise<StaffSession>,
  signal: AbortSignal,
): Promise<StaffSession> {
  const current = await probe
  signal.throwIfAborted()
  const email = account.email?.trim().toLowerCase()
  if (email && current?.email.toLowerCase() === email) return current

  const token = await account.getIdToken()
  signal.throwIfAborted()
  return start(token)
}
