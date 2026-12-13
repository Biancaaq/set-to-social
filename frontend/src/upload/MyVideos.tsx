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
          <p className="eyebrow">Video library</p>
          <h1 className="display">My videos</h1>
          <p>Watch the clips you sent with this account. Only you and authorized staff can access your submissions.</p>
        </div>
      </header>
      <section className="upload-card">
        <UploadEmail user={user} onUser={setUser} invite={null} onInvite={ignoreInvite} locked={false} />
        {user && <VideoCollection key={user.uid} scope="mine" account={user} />}
      </section>
    </main>
  )
}
