import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './ui/theme.css'
import './index.css'
import { InstagramInvite } from './InstagramInvite'
import App from './App.tsx'
import { localDev } from './localDev'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {!localDev && window.location.pathname.replace(/\/$/, '') === '/signup' ? <InstagramInvite /> : <App />}
  </StrictMode>,
)
