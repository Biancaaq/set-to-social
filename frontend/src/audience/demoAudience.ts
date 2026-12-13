/** Synthetic contributor activity only. Artists were on the 2026 lineup;
 * tracks are real releases, NOT a reconstruction of what played at the festival. */
export const lineupSource = 'https://beach-please.ro/previous-editions'
export const demoEvent = 'Beach, Please! 2026'
const catalog = [
  { artist: 'INNA', scene: 'ro', tracks: ['Sun Is Up', 'Hot'] },
  { artist: 'B.U.G. Mafia', scene: 'ro', tracks: ['După blocuri', 'Străzile'] },
  { artist: 'Future', scene: 'international', tracks: ['Mask Off', 'March Madness'] },
  { artist: 'Don Toliver', scene: 'international', tracks: ['No Idea', 'After Party'] },
  { artist: 'Tyla', scene: 'international', tracks: ['Water', 'PUSH 2 START'] },
  { artist: 'Quavo', scene: 'international', tracks: ['WORKIN ME', 'HOTEL LOBBY'] },
] as const

const ageBands = ['18-24', '25-34', '35-44', '45-54', '55-64', '65+'] as const
const random = (() => {
  let seed = 134892
  return () => {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
    return seed / 4294967296
  }
})()
type Recording = { artist: string; track: string; seconds: number; scene: 'ro' | 'international' }
type Profile = { id: string; ageBand: typeof ageBands[number] | null; promotional: boolean; clips: Recording[] }
function recording(index: number, track: number, seconds: number): Recording {
  const entry = catalog[index]
  return { artist: entry.artist, track: entry.tracks[track], seconds, scene: entry.scene }
}

const demoProfile: Profile = {
  id: 'demo-001', ageBand: '18-24', promotional: false,
  clips: [recording(0, 0, 45), recording(0, 1, 21), recording(1, 0, 34), recording(2, 0, 22), recording(3, 0, 19), recording(4, 0, 16)],
}

const profiles: Profile[] = [demoProfile, ...Array.from({ length: 239 }, (_, index): Profile => {
  const roFocused = random() < 0.43
  const uploads = 2 + Math.floor(random() * 7)
  const age = random()
  return {
    id: 'demo-' + String(index + 2).padStart(3, '0'),
    ageBand: age < 0.16 ? null : ageBands[age < 0.47 ? 0 : age < 0.76 ? 1 : age < 0.89 ? 2 : age < 0.95 ? 3 : age < 0.985 ? 4 : 5],
    promotional: random() < 0.41,
    clips: Array.from({ length: uploads }, () => {
      const isRomanian = random() < (roFocused ? 0.8 : 0.17)
      const index = isRomanian ? (random() < 0.62 ? 0 : 1) : 2 + Math.floor(random() * 4)
      return recording(index, Math.floor(random() * 2), 8 + Math.floor(random() * 42))
    }),
  }
})]

type Rank = { name: string; value: number }
type TrackRank = Rank & { artist: string }
function sorted<T extends Rank>(rows: T[]): T[] {
  return rows.sort((a, b) => b.value - a.value || a.name.localeCompare(b.name))
}
function artistSeconds(clips: Recording[]): Rank[] {
  return sorted(catalog.map(({ artist }) => ({
    name: artist, value: clips.filter(clip => clip.artist === artist).reduce((t, clip) => t + clip.seconds, 0),
  })).filter(row => row.value))
}

const favorite = artistSeconds(demoProfile.clips)[0].name
export const demoWrapped = {
  clip_count: demoProfile.clips.length,
  artists: artistSeconds(demoProfile.clips).slice(0, 5),
  tracks: sorted<TrackRank>(demoProfile.clips.map(clip => ({name: clip.track, artist: clip.artist, value: clip.seconds}))).slice(0, 5),
  shared_favorite: {
    artist: favorite,
    others: profiles.filter(p => p.id !== demoProfile.id && artistSeconds(p.clips)[0].name === favorite).length,
    matched_contributors: profiles.length,
  },
}

export const demoAudienceSummary = {
  event: demoEvent,
  contributors: profiles.length,
  match_contributors: profiles.length,
  matched_clips: profiles.reduce((sum, p) => sum + p.clips.length, 0),
  artists: sorted(catalog.map(({artist}) => ({
    name: artist, value: profiles.filter(p => p.clips.some(c => c.artist === artist)).length,
  }))),
  tracks: sorted<TrackRank>(catalog.flatMap(({artist, tracks}) => tracks.map(name => ({
    name, artist, value: profiles.filter(p => p.clips.some(c => c.artist === artist && c.track === name)).length,
  })))).slice(0, 8),
  age_bands: ageBands.map(name => ({ name, value: profiles.filter(p => p.ageBand === name).length })),
  promotion: {
    opted_in: profiles.filter(p => p.promotional).length,
    romanian_artist_interest: profiles.filter(p => p.promotional &&
      p.clips.reduce((total, c) => total + (c.scene === 'ro' ? c.seconds : -c.seconds), 0) > 0).length,
  },
  minimum_group: 5,
}
