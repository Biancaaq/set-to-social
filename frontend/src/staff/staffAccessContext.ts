import { createContext } from 'react'
import type { StaffSession } from '../admin/api'

export type StaffAccess =
  | { kind: 'loading' | 'signed-out' }
  | { kind: 'signed-in'; session: StaffSession }
  | { kind: 'error'; message: string }

export const StaffAccessContext = createContext<StaffAccess>({ kind: 'signed-out' })

export function canViewSubmissions(access: StaffAccess) {
  return access.kind === 'signed-in' && (access.session.role === 'owner' || access.session.role === 'admin')
}
