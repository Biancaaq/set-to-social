/*
 * Sample data for the screens whose API isn't built yet: Footage, Review and Wrapped.
 * Shapes follow backend/app/pipeline/models.py (SyncedClip, Moment, Segment, EditPlan),
 * so swapping in real responses later changes as little as possible. Every screen that
 * uses this says so on screen: it is demo data, not a real event.
 */

export type Mood = 'energetic' | 'calm'
export type TransitionKind = 'cut' | 'crossfade' | 'flash' | 'zoom' | 'whip'

/** The spec's clip statuses (section 7). */
export type ClipStatus =
  | 'uploading'
  | 'compressing'
  | 'analyzing'
  | 'synced'
  | 'ready'
  | 'unsynced'
  | 'flagged'
  | 'failed'
  | 'withdrawn'

export const EVENT = {
  name: 'Festival Main Stage',
  hashtag: 'FestivalMainStage',
  date: 'Sat 12 Dec',
  // Timeline length in seconds: the reference audio.
  duration: 30 * 60,
  setlist: [
    { artist: 'Nova Sector', song: 'Lights Down Low', start: 0 },
    { artist: 'Nova Sector', song: 'Northbound', start: 4 * 60 + 10 },
    { artist: 'Nova Sector', song: 'Pulse Theory', start: 8 * 60 + 45 },
    { artist: 'Nova Sector', song: 'Glass City', start: 13 * 60 + 20 },
    { artist: 'Nova Sector', song: 'Hold the Room', start: 18 * 60 },
    { artist: 'Nova Sector', song: 'Afterglow', start: 23 * 60 + 30 },
  ],
}

export type Contributor = { id: string; handle: string | null; role: 'fan' | 'staff' }

export const CONTRIBUTORS: Contributor[] = [
  { id: 'c1', handle: '@mira.films', role: 'fan' },
  { id: 'c2', handle: '@dan_on_the_rail', role: 'fan' },
  { id: 'c3', handle: null, role: 'fan' },
  { id: 'c4', handle: '@stage_left_cam', role: 'staff' },
  { id: 'c5', handle: '@ionut.live', role: 'fan' },
  { id: 'c6', handle: '@bea.wav', role: 'fan' },
  { id: 'c7', handle: null, role: 'fan' },
  { id: 'c8', handle: '@foh.crew', role: 'staff' },
]

export const handleOf = (id: string) => CONTRIBUTORS.find((c) => c.id === id)?.handle ?? 'A fan'

export type Clip = {
  id: string
  contributor: string
  name: string
  duration: number
  status: ClipStatus
  /** Timeline time the clip starts at, once synced. */
  offset: number | null
  confidence: number | null
  failure?: string
  seed: number
}

export const CLIPS: Clip[] = [
  { id: 'k01', contributor: 'c1', name: 'IMG_4410.MOV', duration: 48, status: 'ready', offset: 548, confidence: 0.97, seed: 3 },
  { id: 'k02', contributor: 'c2', name: 'VID_20261212_2214.mp4', duration: 112, status: 'ready', offset: 520, confidence: 0.94, seed: 8 },
  { id: 'k03', contributor: 'c3', name: 'IMG_0077.MOV', duration: 35, status: 'synced', offset: 571, confidence: 0.88, seed: 11 },
  { id: 'k04', contributor: 'c4', name: 'A001_C014.mp4', duration: 240, status: 'ready', offset: 470, confidence: 0.99, seed: 5 },
  { id: 'k05', contributor: 'c5', name: 'IMG_8812.MOV', duration: 62, status: 'ready', offset: 805, confidence: 0.91, seed: 14 },
  { id: 'k06', contributor: 'c6', name: 'clip_final.mp4', duration: 28, status: 'unsynced', offset: null, confidence: 0.41, seed: 2 },
  { id: 'k07', contributor: 'c7', name: 'IMG_1203.MOV', duration: 74, status: 'analyzing', offset: null, confidence: null, seed: 17 },
  { id: 'k08', contributor: 'c8', name: 'FOH_wide_03.mp4', duration: 300, status: 'ready', offset: 1080, confidence: 0.98, seed: 20 },
  { id: 'k09', contributor: 'c1', name: 'IMG_4433.MOV', duration: 41, status: 'ready', offset: 1122, confidence: 0.95, seed: 23 },
  { id: 'k10', contributor: 'c2', name: 'VID_20261212_2251.mp4', duration: 19, status: 'compressing', offset: null, confidence: null, seed: 26 },
  { id: 'k11', contributor: 'c5', name: 'IMG_8840.MOV', duration: 3, status: 'failed', offset: null, confidence: null, failure: 'This video is 3.0 seconds long. Clips must be at least 5 seconds.', seed: 29 },
  { id: 'k12', contributor: 'c6', name: 'clip_2.mp4', duration: 55, status: 'flagged', offset: 1410, confidence: 0.9, seed: 31 },
  { id: 'k13', contributor: 'c3', name: 'IMG_0091.MOV', duration: 88, status: 'ready', offset: 1395, confidence: 0.93, seed: 34 },
  { id: 'k14', contributor: 'c4', name: 'A001_C022.mp4', duration: 180, status: 'ready', offset: 1360, confidence: 0.99, seed: 37 },
]

export type Segment = {
  clip_id: string
  contributor: string
  start: number
  end: number
  transition: { kind: TransitionKind; duration: number }
  score: number
  reasons: string[]
}

export type Draft = {
  id: string
  version: number
  moment: {
    start: number
    end: number
    mood: Mood
    score: number
    song: string
    contributors: string[]
    reasons: string[]
  }
  segments: Segment[]
  caption: string
  seed: number
}

const caption = (song: string, people: string[]) =>
  `${song} at #FestivalMainStage. Filmed by ${people.map(handleOf).filter((h) => h !== 'A fan').join(' ')}${people.some((p) => handleOf(p) === 'A fan') ? ' and other fans' : ''}.`

export const DRAFTS: Draft[] = [
  {
    id: 'd1',
    version: 1,
    moment: {
      start: 571.2,
      end: 594.1,
      mood: 'energetic',
      score: 0.92,
      song: 'Pulse Theory',
      contributors: ['c1', 'c2', 'c3', 'c4'],
      reasons: ['4 phones filming at once', 'the drop at 9:43'],
    },
    segments: [
      { clip_id: 'k04', contributor: 'c4', start: 571.2, end: 575.0, transition: { kind: 'cut', duration: 0 }, score: 0.81, reasons: ['steady', 'wide stage'] },
      { clip_id: 'k01', contributor: 'c1', start: 575.0, end: 578.8, transition: { kind: 'cut', duration: 0 }, score: 0.88, reasons: ['sharp', 'light show'] },
      { clip_id: 'k02', contributor: 'c2', start: 578.8, end: 582.6, transition: { kind: 'flash', duration: 0.2 }, score: 0.9, reasons: ['crowd jumping', 'on the drop'] },
      { clip_id: 'k03', contributor: 'c3', start: 582.6, end: 586.4, transition: { kind: 'cut', duration: 0 }, score: 0.77, reasons: ['artist close-up'] },
      { clip_id: 'k01', contributor: 'c1', start: 586.4, end: 594.1, transition: { kind: 'zoom', duration: 0.25 }, score: 0.84, reasons: ['movement', 'framing suits 9:16'] },
    ],
    caption: caption('Pulse Theory', ['c1', 'c2', 'c3', 'c4']),
    seed: 4,
  },
  {
    id: 'd2',
    version: 1,
    moment: {
      start: 1395.0,
      end: 1421.7,
      mood: 'calm',
      score: 0.86,
      song: 'Hold the Room',
      contributors: ['c3', 'c4', 'c6'],
      reasons: ['phone lights on', 'people singing along'],
    },
    segments: [
      { clip_id: 'k14', contributor: 'c4', start: 1395.0, end: 1403.9, transition: { kind: 'cut', duration: 0 }, score: 0.83, reasons: ['steady', 'phone lights on'] },
      { clip_id: 'k13', contributor: 'c3', start: 1403.9, end: 1412.8, transition: { kind: 'crossfade', duration: 0.5 }, score: 0.87, reasons: ['people singing along'] },
      { clip_id: 'k12', contributor: 'c6', start: 1412.8, end: 1421.7, transition: { kind: 'crossfade', duration: 0.5 }, score: 0.8, reasons: ['selfie video', 'phone lights on'] },
    ],
    caption: caption('Hold the Room', ['c3', 'c4', 'c6']),
    seed: 9,
  },
  {
    id: 'd3',
    version: 2,
    moment: {
      start: 1122.4,
      end: 1140.9,
      mood: 'energetic',
      score: 0.79,
      song: 'Hold the Room',
      contributors: ['c1', 'c8', 'c5'],
      reasons: ['3 phones filming at once', 'loud crowd'],
    },
    segments: [
      { clip_id: 'k08', contributor: 'c8', start: 1122.4, end: 1126.1, transition: { kind: 'cut', duration: 0 }, score: 0.85, reasons: ['wide stage', 'light show'] },
      { clip_id: 'k09', contributor: 'c1', start: 1126.1, end: 1133.5, transition: { kind: 'whip', duration: 0.2 }, score: 0.82, reasons: ['movement'] },
      { clip_id: 'k08', contributor: 'c8', start: 1133.5, end: 1140.9, transition: { kind: 'cut', duration: 0 }, score: 0.74, reasons: ['steady'] },
    ],
    caption: caption('Hold the Room', ['c1', 'c8']),
    seed: 15,
  },
  {
    id: 'd4',
    version: 1,
    moment: {
      start: 805.5,
      end: 828.3,
      mood: 'energetic',
      score: 0.74,
      song: 'Northbound',
      contributors: ['c5', 'c2'],
      reasons: ['2 phones filming at once', 'loud crowd'],
    },
    segments: [
      { clip_id: 'k05', contributor: 'c5', start: 805.5, end: 809.3, transition: { kind: 'cut', duration: 0 }, score: 0.79, reasons: ['crowd jumping'] },
      { clip_id: 'k02', contributor: 'c2', start: 809.3, end: 816.9, transition: { kind: 'cut', duration: 0 }, score: 0.72, reasons: ['sharp'] },
      { clip_id: 'k05', contributor: 'c5', start: 816.9, end: 828.3, transition: { kind: 'flash', duration: 0.2 }, score: 0.7, reasons: ['on the drop'] },
    ],
    caption: caption('Northbound', ['c5', 'c2']),
    seed: 21,
  },
]

/** Wrapped for one fan (W-1). */
export const WRAPPED = {
  handle: '@mira.films',
  clips: 7,
  minutes: 9.4,
  songs: ['Pulse Theory', 'Glass City', 'Hold the Room'],
  bestShot: { song: 'Pulse Theory', at: '9:35', reasons: ['sharp', 'light show'], score: 0.88, seed: 3 },
  madeTheCut: { clip: 'Pulse Theory', seconds: 11.6, others: 3, seed: 4 },
  reward: { title: 'Free drink at the bar', code: 'SET-7K2Q-MIRA', until: 'Sunday 23:59' },
}

export const formatTime = (s: number) => {
  const m = Math.floor(s / 60)
  return `${m}:${Math.floor(s % 60).toString().padStart(2, '0')}`
}

export const songAt = (t: number) =>
  [...EVENT.setlist].reverse().find((item) => item.start <= t)?.song ?? EVENT.setlist[0].song
