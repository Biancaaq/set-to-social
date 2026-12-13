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
      pipeline={pipeline}
      step="sync"
    >
      <StaffGate pipeline={pipeline}>{() => <SyncPage hashtag={pipeline.hashtag} embedded />}</StaffGate>
    </StaffShell>
  )
}
