import { getApps, initializeApp } from '@firebase/app'
import { getAuth } from '@firebase/auth'
import { localDev } from './localDev'

const projectId = 'set-to-social-35616'
const apiKey = import.meta.env.VITE_FIREBASE_API_KEY?.trim()
const appId = import.meta.env.VITE_FIREBASE_APP_ID?.trim()

function authFor(name: string) {
  if (localDev || !apiKey || !appId) return null
  return getAuth(
    getApps().find((app) => app.name === name) ??
      initializeApp({ apiKey, appId, projectId, authDomain: `${projectId}.firebaseapp.com` }, name),
  )
}

export const auth = authFor(projectId)
export const getUploadAuth = () => authFor(projectId + '-upload')
