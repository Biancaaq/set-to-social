import { EVENT } from '../demo/data'
import SyncPage from '../sync/SyncPage'
import { StaffShell } from './StaffShell'

/** The sync screen as a staff section: the real API, for the event in `?event=`. */
export default function StaffSync() {
  const hashtag = new URLSearchParams(window.location.search).get('event') || EVENT.hashtag
  return (
    <StaffShell
      title="Sync"
      intro="Every clip placed on one timeline by its sound. Clips the sync isn't sure about wait here for you, never placed by guess."
      demo={false}
    >
      <SyncPage hashtag={hashtag} embedded />
    </StaffShell>
  )
}
