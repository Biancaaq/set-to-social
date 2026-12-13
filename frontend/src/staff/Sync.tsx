import SyncPage from '../sync/SyncPage'
import { StaffGate } from './StaffGate'
import { StaffShell } from './StaffShell'
import { usePipeline } from './usePipeline'

/** The sync screen as a staff section: the real API, for the event in `?event=`. */
export default function StaffSync() {
  const pipeline = usePipeline()
  return (
    <StaffShell
      title="Sync"
      intro="Every clip placed on one timeline by its sound, on its own. Clips the sync isn't sure about wait here for you, never placed by guess."
      pipeline={pipeline}
      step="sync"
    >
      <StaffGate pipeline={pipeline}>{() => <SyncPage hashtag={pipeline.hashtag} embedded />}</StaffGate>
    </StaffShell>
  )
}
