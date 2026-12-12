import { useEffect, useState, type ReactNode } from 'react'
import { onIdTokenChanged } from '@firebase/auth'
import { getSession, startSession, type StaffSession } from '../admin/api'
import { auth } from '../firebase'
import { localDev } from '../localDev'
import { StaffAccessContext, type StaffAccess } from './staffAccessContext'

export default function StaffArea({ children }: { children: ReactNode }) {
  const [access, setAccess] = useState<StaffAccess>({ kind: 'loading' })
  useEffect(() => {
    // A local demo session needs no Google account, so ask for one first. Any failure
    // (the production API answers 401 or 404) leaves the Google flow as it always was.
    const lifetime = new AbortController()
    let pending: AbortController | undefined
    let probe: 'pending' | 'ok' | 'failed' = localDev ? 'pending' : 'failed'
    let demo: StaffSession | null = null
    let noAccount = !auth
    let taken = false // a Google account is signing in, and wins over the demo session

    const fallBack = () => {
      if (taken) return
      if (demo) setAccess({ kind: 'signed-in', session: demo })
      else if (probe === 'failed' && noAccount) setAccess({ kind: 'signed-out' })
    }

    if (localDev) void getSession(lifetime.signal).then((session) => {
      if (lifetime.signal.aborted) return
      probe = 'ok'
      demo = session
      fallBack()
    }).catch(() => {
      if (lifetime.signal.aborted) return
      probe = 'failed'
      fallBack()
    })

    if (!localDev && !auth) fallBack()

    const unsub = auth ? onIdTokenChanged(auth, (account) => {
      pending?.abort()
      if (!account) {
        taken = false
        noAccount = true
        fallBack()
        return
      }
      taken = true
      noAccount = false
      const controller = new AbortController()
      pending = controller
      void account.getIdToken().then((token) => startSession(token, controller.signal)).then((session) => {
        if (!controller.signal.aborted) setAccess({ kind: 'signed-in', session })
      }).catch((error: unknown) => {
        if (controller.signal.aborted) return
        if (demo) setAccess({ kind: 'signed-in', session: demo })
        else setAccess({
          kind: 'error',
          message: error instanceof Error ? error.message : 'Could not verify your account.',
        })
      })
    }, () => {
      pending?.abort()
      if (demo) return
      taken = true
      setAccess({ kind: 'error', message: 'Could not verify your account.' })
    }) : undefined
    return () => { lifetime.abort(); pending?.abort(); unsub?.() }
  }, [])

  return <StaffAccessContext.Provider value={access}>{children}</StaffAccessContext.Provider>
}
