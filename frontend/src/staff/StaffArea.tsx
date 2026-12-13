import { useEffect, useState, type ReactNode } from 'react'
import { onIdTokenChanged } from '@firebase/auth'
import { getSession, probeSession, startSession } from '../admin/api'
import { auth } from '../firebase'
import { localDev } from '../localDev'
import { openStaffSession } from './staffSession'
import { StaffAccessContext, type StaffAccess } from './staffAccessContext'

export default function StaffArea({ children }: { children: ReactNode }) {
  const [access, setAccess] = useState<StaffAccess>({ kind: auth || localDev ? 'loading' : 'signed-out' })
  useEffect(() => {
    const lifetime = new AbortController()
    if (localDev) {
      void getSession(lifetime.signal).then(session => {
        if (!lifetime.signal.aborted) setAccess({ kind: 'signed-in', session })
      }).catch(() => {
        if (!lifetime.signal.aborted) setAccess({ kind: 'signed-out' })
      })
      return () => lifetime.abort()
    }

    if (!auth) return

    let pending: AbortController | undefined
    // Ask FastAPI while Firebase restores the account. Never show a session for a
    // signed-out Firebase user or an account whose email does not match the cookie.
    let firstProbe: ReturnType<typeof probeSession> | undefined = probeSession(lifetime.signal)
    const unsub = onIdTokenChanged(auth, account => {
      pending?.abort()
      const initial = firstProbe
      firstProbe = undefined
      if (!account) {
        setAccess({ kind: 'signed-out' })
        return
      }

      const controller = new AbortController()
      pending = controller
      setAccess({ kind: 'loading' })
      void openStaffSession(
        account,
        // Later callbacks can carry a refreshed Firebase token; renew the cookie then.
        initial ?? Promise.resolve(null),
        token => startSession(token, controller.signal),
        controller.signal,
      ).then(session => {
        if (!controller.signal.aborted) setAccess({ kind: 'signed-in', session })
      }).catch((error: unknown) => {
        if (!controller.signal.aborted) setAccess({
          kind: 'error',
          message: error instanceof Error ? error.message : 'Could not verify your account.',
        })
      })
    }, () => {
      pending?.abort()
      setAccess({ kind: 'error', message: 'Could not verify your account.' })
    })
    return () => { lifetime.abort(); pending?.abort(); unsub() }
  }, [])

  return <StaffAccessContext.Provider value={access}>{children}</StaffAccessContext.Provider>
}
