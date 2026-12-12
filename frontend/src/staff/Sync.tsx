import SyncPage from '../sync/SyncPage'
import { PillLink } from '../ui/Pill'
import { withEvent } from './pipeline'
import { StaffGate } from './StaffGate'
import { StaffShell } from './StaffShell'
import { usePipeline } from './usePipeline'

/** The sync screen as a staff section: the real API, for the event in `?event=`. */
export default function StaffSync() {
  const pipeline = usePipeline()
  return (
    <StaffShell
      title="Sync"
      intro="Every clip placed on one timeline by its sound. Clips the sync isn't sure about wait here for you, never placed by guess."
      pipeline={pipeline}
      step="sync"
    >
      <StaffGate pipeline={pipeline}>
        {({ sync }) => (
          <>
            {/* With every clip synced, the step strip above already points to Select. */}
            {sync.generated_at && sync.pending > 0 && (
              <div className="card step-note">
                <p role="status">
                  {sync.pending === 1
                    ? '1 new clip arrived since the last sync. Run it again to place it.'
                    : `${sync.pending} new clips arrived since the last sync. Run it again to place them.`}
                </p>
                <PillLink to={withEvent('/staff/review')} variant="violet" size="sm">
                  Choose the segments
                </PillLink>
              </div>
            )}
            <SyncPage hashtag={pipeline.hashtag} embedded />
          </>
        )}
      </StaffGate>
    </StaffShell>
  )
}
