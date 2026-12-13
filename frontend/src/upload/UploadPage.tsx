import { type ChangeEvent, type ReactNode, useEffect, useMemo, useRef, useState } from 'react'
import { type UploadDetails, getPreview, getProgress } from './api'
import { useEventInfo } from './useEventInfo'
import { getDeviceId } from './device'
import { checkFile, formatBytes, readDuration, uploadFile, type Phase } from './uploader'
import { ClipArt } from '../ui/ClipArt'
import { Link } from '../ui/router'
import { navigate } from '../ui/navigation'
import { Pill, PillLink } from '../ui/Pill'
import type { User } from '@firebase/auth'
import { localDev } from '../localDev'
import { UploadEmail } from './UploadEmail'
import { UploadPrivacy } from './UploadPrivacy'
import { clearUploadInvite, readUploadInvite } from './instagramInvite'
import { rememberedCredit, saveCredit, uploadCreditKey, type Credit } from './staffUploadCredit'
import './UploadPage.css'

type Item = {
  id: number
  file: File
  seconds: number | null
  state: 'checking' | 'selected' | 'rejected' | 'queued' | Phase | 'done' | 'failed'
  sent: number
  details?: UploadDetails
  message?: string
  clipId?: string
  token?: string
  credit?: { key: string; value: Credit; scope: string }
}

export default function UploadPage({ hashtag, embedded = false, staffAccount, onClipSent }: {
  hashtag: string
  embedded?: boolean
  staffAccount?: string
  onClipSent?: () => void
}) {
  const { event, loadError } = useEventInfo(hashtag)
  const clipSent = useRef(onClipSent)
  useEffect(() => { clipSent.current = onClipSent }, [onClipSent])
  const [deviceId] = useState(getDeviceId)

  const [handle, setHandle] = useState('')
  const [emailUser, setEmailUser] = useState<User | null>(null)
  const emailReady = localDev || Boolean(emailUser?.emailVerified && emailUser.email)
  const [consent, setConsent] = useState(false)
  const creditKey = uploadCreditKey(staffAccount, localDev ? 'local' : emailUser?.uid, hashtag)
  const storedCredit = useMemo(() => rememberedCredit(creditKey), [creditKey])
  const [savedCredit, setSavedCredit] = useState<{ key: string; value: Credit }>()
  const credit = savedCredit?.key && savedCredit.key === creditKey ? savedCredit.value : storedCredit
  const draftScope = JSON.stringify([creditKey, event?.consent.version, event?.consent.text])
  const [staffDraft, setStaffDraft] = useState<{ scope: string; handle?: string; consent?: boolean }>()
  const activeDraft = staffDraft?.scope === draftScope ? staffDraft : undefined
  const enteredHandle = embedded ? activeDraft?.handle ?? credit?.handle ?? '' : handle
  const batchConsent = embedded ? activeDraft?.consent === true : consent
  const quickConfirm = Boolean(embedded && credit && activeDraft?.handle === undefined &&
    credit.version === event?.consent.version && credit.text === event?.consent.text)
  const setStaffField = (field: { handle?: string; consent?: boolean }) => {
    setStaffDraft({ ...activeDraft, ...field, scope: draftScope })
  }
  const [invite, setInvite] = useState(() => embedded ? null : readUploadInvite())
  const [verified, setVerified] = useState(false)
  const [inviteError, setInviteError] = useState('')
  const [confirming, setConfirming] = useState(false)
  const detailsForm = useRef<HTMLFormElement>(null)

  useEffect(() => {
    if (!invite) return
    const controller = new AbortController()
    void fetch('/api/instagram/invite/preview', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token: invite }),
      signal: controller.signal,
    }).then(async response => {
      if (!response.ok) throw new Error()
      const data = await response.json() as { username: string }
      if (!controller.signal.aborted) {
        setHandle(data.username)
        setVerified(true)
      }
    }).catch(() => {
      if (!controller.signal.aborted) {
        clearUploadInvite()
        setInvite(null)
        setInviteError('This invitation could not be verified. Enter your Instagram username manually.')
      }
    })
    return () => controller.abort()
  }, [invite])

  const [items, setItems] = useState<Item[]>([])
  const nextId = useRef(1)
  const running = useRef(false)
  const [tick, setTick] = useState(0)
  const [stayHere, setStayHere] = useState(false)
  const sentCount = items.filter(item => item.state === 'done').length
  const canOpenLibrary = !embedded && !localDev && Boolean(emailUser)
  const openingLibrary = canOpenLibrary && !stayHere && sentCount > 0 && sentCount === items.length
  const wrappedUrl = event?.wrapped_enabled ? `/w/${encodeURIComponent(event.hashtag)}` : null
  useEffect(() => {
    if (!openingLibrary) return
    const timer = window.setTimeout(() => navigate('/my-videos'), 5000)
    return () => window.clearTimeout(timer)
  }, [openingLibrary])

  const update = (id: number, change: Partial<Item>) =>
    setItems((list) => list.map((item) => (item.id === id ? { ...item, ...change } : item)))

  // Upload queued files one at a time, so a weak signal isn't split between them.
  useEffect(() => {
    if (running.current || !event) return
    const next = items.find((item) => item.state === 'queued')
    if (!next?.details) return
    running.current = true
    uploadFile(event.hashtag, deviceId, next.file, next.seconds, next.details, (sent, phase) =>
      update(next.id, { sent, state: phase }),
    )
      .then((result) => {
        if (result.status === 'failed') {
          update(next.id, { state: 'failed', message: result.failure_reason ?? undefined })
          return
        }
        update(next.id, {
          state: 'done', sent: next.file.size, clipId: result.clip_id, token: result.token,
        })
        if (next.credit) {
          saveCredit(next.credit.key, next.credit.value)
          setSavedCredit(next.credit)
          setStaffDraft(current => current?.scope === next.credit?.scope ? undefined : current)
        }
        clipSent.current?.()
      })
      .catch((e: unknown) =>
        update(next.id, {
          state: 'failed',
          message: e instanceof Error ? e.message : 'Something went wrong.',
        }),
      )
      .finally(() => {
        running.current = false
        setTick((t) => t + 1) // Look for the next queued file.
      })
  }, [items, event, tick, deviceId])

  const Container = embedded ? 'section' : 'main'
  const containerClass = embedded ? 'upload upload-embedded' : 'upload page'
  if (loadError) {
    return (
      <Container className={containerClass}>
        <p className="upload-error" role="alert">{loadError}</p>
      </Container>
    )
  }
  if (!event) {
    return (
      <Container className={containerClass}>
        <p className="upload-muted upload-loading">Loading…</p>
      </Container>
    )
  }

  const { limits } = event

  const handleReady = /^@?[A-Za-z0-9._]{1,30}$/.test(enteredHandle.trim())
  const waitingForInvite = Boolean(invite && !verified)
  const missing = [
    ...(waitingForInvite ? ['wait for your Instagram invite to load'] :
      handleReady ? [] : ['enter your Instagram username']),
    ...(batchConsent || quickConfirm ? [] : ['accept the upload terms']),
    ...(emailReady ? [] : ['verify your email']),
  ]
  const selectedCount = items.filter(item => item.state === 'selected').length
  const visibleItems = items.filter(item => item.state !== 'done')
  const failedCount = visibleItems.filter(item => item.state === 'failed').length
  const completed = sentCount > 0 && visibleItems.length === 0
  const checking = items.some(item => item.state === 'checking')
  const uploading = items.some(item => ['queued', 'uploading', 'reconnecting', 'offline'].includes(item.state))
  const showDetails = (!embedded && !completed) || selectedCount > 0 || uploading || failedCount > 0 || confirming
  const canSend = event.open && selectedCount > 0 && !checking && !uploading && !confirming && missing.length === 0

  const activeTransfer = items.find(item => ['uploading', 'reconnecting', 'offline'].includes(item.state))
  const transferTitle = activeTransfer?.state === 'offline' ? 'Waiting for an internet connection'
    : activeTransfer?.state === 'reconnecting' ? 'Reconnecting to resume upload'
      : activeTransfer?.state === 'uploading' ? 'Uploading videos' : 'Starting upload'
  const uploadLabel = `${quickConfirm ? 'Confirm & upload' : 'Upload'} ${selectedCount} ${selectedCount === 1 ? 'video' : 'videos'}`

  async function sendSelected() {
    if (!canSend || !detailsForm.current?.reportValidity() || !event) return
    const details: UploadDetails = {
      handle: enteredHandle.trim(),
      getIdToken: emailUser ? () => emailUser.getIdToken() : undefined,
      instagram_invite: verified ? invite ?? undefined : undefined,
      consent: batchConsent || quickConfirm,
      consent_version: event.consent.version,
    }
    const selected = new Set(items.filter(item => item.state === 'selected').map(item => item.id))
    if (details.instagram_invite) {
      setConfirming(true)
      setInviteError('')
      try {
        const response = await fetch('/api/instagram/invite/confirm', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ token: details.instagram_invite }),
        })
        if (response.status === 400) {
          clearUploadInvite()
          setInvite(null)
          setVerified(false)
          setHandle('')
          setInviteError('This invitation has expired. Enter your Instagram username to continue.')
          return
        }
        if (!response.ok) throw new Error()
      } catch {
        setInviteError('Could not confirm your Instagram invitation. Try uploading again.')
        return
      } finally {
        setConfirming(false)
      }
    }
    const uploadCredit = creditKey ? { key: creditKey, scope: draftScope, value: {
      handle: details.handle, version: event.consent.version, text: event.consent.text,
    } } : undefined
    if (embedded) setStaffField({ consent: false })
    setStayHere(false)
    setItems(list => list.map(item => selected.has(item.id) && item.state === 'selected'
      ? { ...item, details, credit: uploadCredit, state: 'queued' } : item))
  }

  const addFiles = async (files: File[]) => {
    if (!files.length || !event.open) return

    const added: Item[] = files.map((file) => ({
      id: nextId.current++,
      file,
      seconds: null,
      sent: 0,
      state: 'checking',
    }))
    setItems((list) => [...list, ...added])

    for (const item of added) {
      const seconds = await readDuration(item.file)
      const problem = checkFile(item.file, seconds, limits)
      update(item.id, problem ? { state: 'rejected', message: problem } : { state: 'selected', seconds })
    }
  }

  const onPick = (e: ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? [])
    e.target.value = '' // Lets the same file be picked again, for example to resume.
    void addFiles(files)
  }

  return (
    <Container className={containerClass}>
      {!embedded && <header className="upload-header">
        <ClipArt seed={7} className="upload-header-art" />
        <div className="upload-header-copy">
          <p className="upload-tag">#{event.hashtag}</p>
          <h1 className="display">{event.name}</h1>
          <p>
            Send us your videos from tonight. The best moments become the official clip, and
            you get your own recap of the night.
          </p>
        </div>
      </header>}

      {!event.open && (
        <p className="upload-error" role="alert">
          Uploads for this event are closed.
        </p>
      )}

      <section className="upload-card upload-flow" aria-label="Submit footage">
        {sentCount > 0 && <section className={embedded ? 'staff-upload-receipt' : 'upload-complete'} aria-label="Upload receipt">
          <div role="status">
            <h2>{sentCount === 1 ? '1 clip uploaded' : `${sentCount} clips uploaded`}</h2>
            <p>{embedded ? 'Track processing and play previews in the event footage list.'
              : openingLibrary ? 'Opening My videos in five seconds.'
                : 'Your clips were received. You do not need to upload them again.'}</p>
          </div>
          {canOpenLibrary && <div className="upload-email-actions">
            <PillLink to="/my-videos" size="sm">Go to My videos</PillLink>
            {wrappedUrl && <PillLink to={wrappedUrl} size="sm" variant="ghost">Open my Wrapped</PillLink>}
            {openingLibrary && <Pill type="button" variant="ghost" size="sm" onClick={() => setStayHere(true)}>Stay here</Pill>}
          </div>}
          {!embedded && <details className="upload-sent-list">
            <summary className={localDev ? 'pill pill-primary pill-sm upload-sent-action' : undefined}>
              {localDev ? 'View my uploaded clips' : 'Compare uploaded clips'}
            </summary>
            {localDev && <p className="upload-muted upload-sent-explainer">Only clips sent from this page are shown in local preview.</p>}
            {items.filter(item => item.state === 'done').map(item =>
              <SentClip key={item.id} item={item} />)}
          </details>}
        </section>}
        <section className="upload-stage">
          {embedded ? (
            <header className="staff-upload-heading">
              <h2>Add footage</h2>
              <p className="upload-muted">Choose files first, then add credit and confirm the upload.</p>
            </header>
          ) : <UploadStage number="01" title="Choose videos"
            description="Add clips now. Nothing is sent until you complete the steps below and tap Upload." />}
          <DropZone enabled={event.open} onDrop={addFiles}>
            <label className={event.open ? 'pill pill-primary pill-lg upload-pick' : 'pill pill-primary pill-lg upload-pick is-disabled'}>
              <input
                type="file"
                accept="video/mp4,video/quicktime,.mp4,.mov"
                multiple
                disabled={!event.open}
                onChange={onPick}
              />
              {items.length > 0 ? 'Add more videos' : 'Choose videos'}
            </label>
          </DropZone>
          <p className="upload-muted upload-format-note">
            MP4 or MOV · {limits.min_seconds} seconds to {limits.max_seconds / 60} minutes · Up to{' '}
            {formatBytes(limits.max_bytes)} each
          </p>
          {visibleItems.length > 0 && (
            <ul className="upload-list" aria-label={embedded ? 'Upload queue' : undefined}>
              {visibleItems.map(item => (
                <FileRow key={item.id} item={item}
                  onRemove={() => setItems(list => list.filter(entry => entry.id !== item.id))}
                  onRetry={item.state === 'failed' && event.open && !uploading && !confirming
                    ? () => update(item.id, { state: 'selected', message: undefined }) : undefined} />
              ))}
            </ul>
          )}
        </section>

        {event.open && !localDev && <section className="upload-stage">
          {embedded ? <h3>Verify your email</h3> :
            <UploadStage number="02" title="Verify your email" description="Use Google or get a sign-in link. No password needed." />}
          <UploadEmail user={emailUser} onUser={setEmailUser} invite={invite}
            onInvite={setInvite} locked={uploading || confirming} />
          {emailUser && <p className="upload-stage-link"><Link to="/my-videos">See my uploaded videos</Link></p>}
        </section>}
        {event.open && showDetails && <form ref={detailsForm} className="upload-stage upload-details" onSubmit={event => event.preventDefault()}>
          {embedded ? <h3>Credit and permission</h3> : <UploadStage number={localDev ? '02' : '03'} title="Add your details"
            description="We’ll use your Instagram username to credit any clip we publish." />}
          <label className="upload-field">
            <span>Instagram username {verified && <strong className="upload-verified-tag">Verified</strong>}</span>
            <input required autoCapitalize="none" autoComplete="off" spellCheck={false} pattern="@?[A-Za-z0-9._]{1,30}"
              placeholder="@yourusername" value={enteredHandle} readOnly={verified || quickConfirm}
              disabled={confirming || (embedded && uploading)}
              onChange={event => embedded ? setStaffField({ handle: event.target.value }) : setHandle(event.target.value)} />
          </label>
          {verified && <button type="button" disabled={confirming} onClick={() => {
            setVerified(false)
            setInvite(null)
            clearUploadInvite()
            setInviteError('')
          }}>Use a different username</button>}
          {invite && !verified && <p role="status">Verifying Instagram username…</p>}
          {inviteError && <p role="status">{inviteError}</p>}
          {quickConfirm && !uploading && <Pill type="button" size="sm" variant="ghost"
            onClick={() => setStaffField({ handle: enteredHandle, consent: false })}>Change username</Pill>}
          <UploadPrivacy />
          {quickConfirm ? <p id="staff-upload-terms" className="upload-muted">
            By selecting Confirm &amp; upload, you confirm for the clips in this batch: {event.consent.text}
          </p> : <label className="upload-consent">
            <input type="checkbox" required disabled={confirming || (embedded && uploading)} checked={batchConsent}
              onChange={event => embedded ? setStaffField({ consent: event.target.checked }) : setConsent(event.target.checked)} />
            <span>{event.consent.text}</span>
          </label>}
        </form>}
        {event.open && !completed && <section className="upload-stage upload-submit">
          {confirming ? <UploadStatus active title="Confirming your Instagram invitation" />
            : uploading ? <UploadStatus active={activeTransfer?.state !== 'offline'} title={transferTitle}
              description="Keep this page open. If you have to leave, select the same file later to resume." />
              : checking ? <UploadStatus active title="Checking your videos"
                description="Checking the file type, size and duration before sending." />
                : selectedCount > 0 && missing.length ? (
                  <div className="upload-auth-note" role="status">
                    <strong>Before uploading:</strong>
                    <ul>{missing.map(step => <li key={step}>{step}</li>)}</ul>
                  </div>
                ) : canSend ? (
                  <Pill type="button" aria-describedby={quickConfirm ? 'staff-upload-terms' : undefined} onClick={() => void sendSelected()}>
                    {uploadLabel}
                  </Pill>
                ) : failedCount ? <UploadStatus title="Some clips did not upload"
                  description="Use Retry next to a failed clip. Already uploaded clips will not be sent again." />
                  : <UploadStatus title={visibleItems.length ? 'No valid videos selected' : 'Choose videos to get started'}
                    description={visibleItems.length ? 'Check the messages by each file, then choose a supported video.' : 'Nothing is being uploaded yet.'} />}
        </section>}
      </section>
    </Container>
  )
}

function UploadStatus({ title, description, active = false }: { title: string; description?: string; active?: boolean }) {
  return (
    <div className="upload-state" role="status">
      {active && <span className="upload-state-spinner" aria-hidden="true" />}
      <div>
        <strong>{title}</strong>
        {description && <p className="upload-muted">{description}</p>}
      </div>
    </div>
  )
}

function UploadStage({ number, title, description }: { number: string; title: string; description: string }) {
  return (
    <header className="upload-stage-heading">
      <span className="upload-stage-number" aria-hidden="true">{number}</span>
      <div>
        <h2>{title}</h2>
        <p>{description}</p>
      </div>
    </header>
  )
}

/**
 * A dotted box that takes video files dragged in from the computer. The drop is
 * caught anywhere in the window: a file that missed the box would be opened by the
 * browser, which leaves the page and stops any upload in progress.
 */
function DropZone({
  enabled,
  onDrop,
  children,
}: {
  enabled: boolean
  onDrop: (files: File[]) => void
  children: ReactNode
}) {
  const [over, setOver] = useState(false)

  useEffect(() => {
    // Dragged text or links are left to the browser.
    const hasFiles = (e: DragEvent) => e.dataTransfer?.types.includes('Files') ?? false

    const onOver = (e: DragEvent) => {
      if (!hasFiles(e)) return
      e.preventDefault() // Allows the drop here.
      if (e.dataTransfer) e.dataTransfer.dropEffect = enabled ? 'copy' : 'none'
      setOver(true)
    }
    const onLeave = (e: DragEvent) => {
      if (!e.relatedTarget) setOver(false) // Left the window, not just one element.
    }
    const onFileDrop = (e: DragEvent) => {
      if (!hasFiles(e)) return
      e.preventDefault()
      setOver(false)
      if (enabled) onDrop(Array.from(e.dataTransfer?.files ?? []))
    }

    window.addEventListener('dragenter', onOver)
    window.addEventListener('dragover', onOver)
    window.addEventListener('dragleave', onLeave)
    window.addEventListener('drop', onFileDrop)
    return () => {
      window.removeEventListener('dragenter', onOver)
      window.removeEventListener('dragover', onOver)
      window.removeEventListener('dragleave', onLeave)
      window.removeEventListener('drop', onFileDrop)
    }
  }, [enabled, onDrop])

  return (
    <div className={`upload-drop${enabled ? '' : ' is-off'}${over && enabled ? ' is-over' : ''}`}>
      {enabled && (
        <p className="upload-drop-hint">
          {over ? 'Release to add your videos' : 'Drag and drop your videos here'}
        </p>
      )}
      {children}
    </div>
  )
}

function FileRow({ item, onRemove, onRetry }: { item: Item; onRemove: () => void; onRetry?: () => void }) {
  const pct = item.file.size ? Math.floor((item.sent / item.file.size) * 100) : 0
  const status = {
    checking: 'Checking…',
    selected: 'Selected · not uploaded yet',
    queued: 'Waiting',
    uploading: `Uploading ${pct}%`,
    reconnecting: `Connection lost. Retrying… ${pct}%`,
    offline: `Waiting for signal… ${pct}%`,
    done: 'Sent',
    rejected: item.message,
    failed: item.message ?? 'Upload failed.',
  }[item.state]
  const showBar = ['uploading', 'reconnecting', 'offline'].includes(item.state)

  return (
    <li className={`upload-item is-${item.state}`}>
      <div className="upload-item-top">
        <span className="upload-item-name" title={item.file.name}>{item.file.name}</span>
        <span className="upload-muted">{formatBytes(item.file.size)}</span>
      </div>
      {showBar && (
        <div className="upload-bar" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
          <div style={{ width: `${pct}%` }} />
        </div>
      )}
      <p className="upload-item-status" aria-live="polite">
        {status}
      </p>
      {onRetry && <Pill type="button" size="sm" onClick={onRetry} aria-label={'Retry ' + item.file.name}>Retry</Pill>}
      {(['checking', 'selected', 'rejected'].includes(item.state) || onRetry) && (
        <Pill type="button" variant="ghost" size="sm" onClick={onRemove} aria-label={'Remove ' + item.file.name}>Remove</Pill>
      )}
    </li>
  )
}


function SentClip({ item }: { item: Item }) {
  const [open, setOpen] = useState(false)
  return (
    <details className="upload-sent-clip" onToggle={event => setOpen(event.currentTarget.open)}>
      <summary>{item.file.name}</summary>
      {open && item.clipId && item.token && <ClipPreview file={item.file} clipId={item.clipId} token={item.token} />}
    </details>
  )
}

type Copy =
  | { state: 'waiting' }
  | { state: 'ready'; url: string; bytes: number }
  | { state: 'failed' }
  | { state: 'later' }

/**
 * The video that was just sent, side by side: the original from the phone, which shows
 * at once, and the server's compressed copy once it's made. They play together.
 */
function ClipPreview({ file, clipId, token }: { file: File; clipId: string; token: string }) {
  const original = useRef<HTMLVideoElement>(null)
  const compressed = useRef<HTMLVideoElement>(null)
  const [copy, setCopy] = useState<Copy>({ state: 'waiting' })
  const [originalPlays, setOriginalPlays] = useState(true)
  const copyUrl = copy.state === 'ready' ? copy.url : null

  useEffect(() => {
    const el = original.current
    if (!el) return
    const url = URL.createObjectURL(file)
    el.src = url
    return () => URL.revokeObjectURL(url)
  }, [file])

  // Once the copy is here, load it muted (both have the same sound) and keep the two
  // players in step: playing, pausing or seeking one does the same to the other.
  useEffect(() => {
    const a = original.current
    const b = compressed.current
    if (!a || !b || !copyUrl) return
    b.src = copyUrl
    b.muted = true

    const link = (from: HTMLVideoElement, to: HTMLVideoElement) => {
      const onPlay = () => {
        if (!to.paused) return
        to.currentTime = from.currentTime
        to.play().catch(() => {}) // A player that can't play this format stays still.
      }
      const onPause = () => {
        if (!to.paused) to.pause()
      }
      const onSeeked = () => {
        if (Math.abs(to.currentTime - from.currentTime) > 0.25) to.currentTime = from.currentTime
      }
      from.addEventListener('play', onPlay)
      from.addEventListener('pause', onPause)
      from.addEventListener('seeked', onSeeked)
      return () => {
        from.removeEventListener('play', onPlay)
        from.removeEventListener('pause', onPause)
        from.removeEventListener('seeked', onSeeked)
      }
    }
    const unlinkAB = link(a, b)
    const unlinkBA = link(b, a)
    return () => {
      unlinkAB()
      unlinkBA()
    }
  }, [copyUrl])

  // Ask until the compressed copy is made or has failed, waiting a little longer each
  // time: from 2 s up to 30 s, so a long video doesn't mean hundreds of requests.
  useEffect(() => {
    let cancelled = false
    let timer: number | undefined
    let url: string | undefined
    let delay = 2000
    const check = async () => {
      try {
        const progress = await getProgress(clipId, token)
        if (progress.status === 'compressed') {
          const blob = await getPreview(clipId, token)
          if (cancelled) return
          url = URL.createObjectURL(blob)
          setCopy({ state: 'ready', url, bytes: progress.preview_bytes ?? blob.size })
          return
        }
        if (progress.status === 'failed') {
          if (!cancelled) setCopy({ state: 'failed' })
          return
        }
        if (progress.status === 'uploaded' && progress.can_compress === false) {
          // No ffmpeg on the server yet. Keep checking now and then: once it's
          // installed, the copy is made without a restart.
          if (!cancelled) setCopy({ state: 'later' })
          delay = 30_000
        } else if (!cancelled) {
          setCopy({ state: 'waiting' })
        }
      } catch {
        // No signal or the API is restarting: try again.
      }
      if (cancelled) return
      timer = window.setTimeout(check, delay)
      delay = Math.min(delay * 1.5, 30_000)
    }
    void check()
    return () => {
      cancelled = true
      window.clearTimeout(timer)
      if (url) URL.revokeObjectURL(url)
    }
  }, [clipId, token])

  const saved =
    copy.state === 'ready' && file.size ? Math.round((1 - copy.bytes / file.size) * 100) : null

  return (
    <div className="upload-preview">
      <figure>
        <figcaption>
          Original <span>{formatBytes(file.size)}</span>
        </figcaption>
        <video
          ref={original}
          controls
          playsInline
          preload="metadata"
          onError={() => setOriginalPlays(false)}
        />
        {!originalPlays && (
          <p className="upload-muted">This browser can't play the original's format.</p>
        )}
      </figure>

      <figure>
        <figcaption>
          Compressed {copy.state === 'ready' && <span>{formatBytes(copy.bytes)}</span>}
        </figcaption>
        {/* Always rendered, so the ref exists when the copy arrives. */}
        <video
          ref={compressed}
          controls
          playsInline
          preload="metadata"
          hidden={copy.state !== 'ready'}
        />
        {copy.state !== 'ready' && (
          <div className="upload-preview-empty">
            {copy.state === 'waiting' && 'Making the compressed copy…'}
            {copy.state === 'failed' && "Couldn't make a compressed copy. The original is saved."}
            {copy.state === 'later' && 'The compressed copy will be made later.'}
          </div>
        )}
      </figure>

      {saved !== null && (
        <p className="upload-muted upload-preview-note">
          540p at 30 fps. {saved > 0 ? `The copy is ${saved}% smaller.`
            : saved < 0 ? `The copy is ${Math.abs(saved)}% larger.` : 'Both files are about the same size.'}
          {' '}The two play together; the copy starts muted.
        </p>
      )}
    </div>
  )
}
