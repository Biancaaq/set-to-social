import { useEffect, useState, type ReactNode } from 'react'
import { onIdTokenChanged } from '@firebase/auth'
import { startSession } from '../admin/api'
import { auth } from '../firebase'
import { StaffAccessContext, type StaffAccess } from './staffAccessContext'

export default function StaffArea({ children }: { children: ReactNode }) {
  const [access, setAccess] = useState<StaffAccess>({ kind: auth ? 'loading' : 'signed-out' })
  useEffect(() => {
    if (!auth) return
    let pending: AbortController | undefined
    const unsub = onIdTokenChanged(auth, (account) => {
      pending?.abort()
      if (!account) {
        setAccess({ kind: 'signed-out' })
        return
      }
      const controller = new AbortController()
      pending = controller
      void account.getIdToken().then((token) => startSession(token, controller.signal)).then((session) => {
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
    return () => { pending?.abort(); unsub() }
  }, [])

  return <StaffAccessContext.Provider value={access}>{children}</StaffAccessContext.Provider>
}
