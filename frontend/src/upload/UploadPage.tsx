import { ClipArt } from '../ui/ClipArt'
import { UploadQueue } from './UploadQueue'
import { useEventInfo } from './useEventInfo'
import './UploadPage.css'

export default function UploadPage({ hashtag }: { hashtag: string }) {
  const { event, loadError } = useEventInfo(hashtag)

  if (loadError) {
    return (
      <main className="upload page">
        <p className="upload-error" role="alert">{loadError}</p>
      </main>
    )
  }
  if (!event) {
    return (
      <main className="upload page">
        <p className="upload-muted upload-loading">Loading…</p>
      </main>
    )
  }

  return (
    <main className="upload page">
      <header className="upload-header">
        <ClipArt seed={7} className="upload-header-art" />
        <div className="upload-header-copy">
          <p className="upload-tag">#{event.hashtag}</p>
          <h1 className="display">{event.name}</h1>
          <p>
            Send us your videos from tonight. The best moments become the official clip, and
            you get your own recap of the night.
          </p>
        </div>
      </header>

      <UploadQueue event={event} />
    </main>
  )
}
