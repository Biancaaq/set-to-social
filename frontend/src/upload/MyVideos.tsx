import { useState } from 'react'
import type { User } from '@firebase/auth'
import { UploadEmail } from './UploadEmail'
import { VideoCollection } from './VideoCollection'
import './UploadPage.css'

const ignoreInvite = () => {}

export default function MyVideos() {
  const [user, setUser] = useState<User | null>(null)

  return (
    <main className="upload page video-library">
      <header className="upload-header">
        <div className="upload-header-copy">
          <p className="eyebrow">Your account</p>
          <h1 className="display">My videos</h1>
          <p>Find the clips you uploaded and your personal Wrapped for each eligible event.</p>
        </div>
      </header>
      <section className="upload-card">
        {!user && <div className="video-account-intro">
          <h2>Sign in to your library</h2>
          <p className="upload-muted">Use the same Google account or verified email you used to upload. Other viewers cannot see your library.</p>
        </div>}
        <UploadEmail user={user} onUser={setUser} invite={null} onInvite={ignoreInvite} locked={false} />
        {user && <VideoCollection key={user.uid} scope="mine" account={user} />}
      </section>
    </main>
  )
}
