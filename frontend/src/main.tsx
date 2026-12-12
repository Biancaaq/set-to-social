import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './ui/theme.css'
import './index.css'
import { openInstagramUpload } from './upload/instagramInvite'
import App from './App.tsx'
import { localDev } from './localDev'

if (!localDev) openInstagramUpload()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
