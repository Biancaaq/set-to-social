import { getApps, initializeApp } from '@firebase/app'
import { getAuth } from '@firebase/auth'
import { localDev } from './localDev'

const projectId = 'set-to-social-35616'
const apiKey = import.meta.env.VITE_FIREBASE_API_KEY?.trim()
const appId = import.meta.env.VITE_FIREBASE_APP_ID?.trim()

export const auth =
  !localDev && apiKey && appId
    ? getAuth(
        getApps().find((app) => app.name === projectId) ??
          initializeApp({ apiKey, appId, projectId, authDomain: `${projectId}.firebaseapp.com` }, projectId),
      )
    : null
