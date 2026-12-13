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

/** The pipeline screens are for owners and admins, like submissions. */
export const canUsePipeline = canViewSubmissions

/** Owners can always edit; an admin may be read-only. */
export function canEditPipeline(access: StaffAccess) {
  return canUsePipeline(access) && access.kind === 'signed-in' && access.session.can_edit
}
