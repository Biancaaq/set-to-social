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

const genreByArtist = ['Dance', 'Hip-hop', 'Trap', 'Trap', 'R&B', 'Hip-hop'] as const

const adultAgeBands = ['18-24', '25-34', '35-44', '45-54', '55-64', '65+'] as const
const ageBands = ['Under 18', ...adultAgeBands] as const
const random = (() => {
  let seed = 134892
  return () => {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
    return seed / 4294967296
  }
})()
type Recording = { artist: string; track: string; genre: string; seconds: number; scene: 'ro' | 'international' }
type Profile = { id: string; ageBand: typeof ageBands[number] | null; promotional: boolean; clips: Recording[] }
function recording(index: number, track: number, seconds: number): Recording {
  const entry = catalog[index]
  return { artist: entry.artist, track: entry.tracks[track], genre: genreByArtist[index], seconds, scene: entry.scene }
}

const demoProfile: Profile = {
  id: 'demo-001', ageBand: '18-24', promotional: false,
  clips: [recording(0, 0, 45), recording(0, 1, 21), recording(1, 0, 34), recording(2, 0, 22), recording(3, 0, 19), recording(4, 0, 16)],
}

const profiles: Profile[] = [demoProfile, ...Array.from({ length: 239 }, (_, index): Profile => {
  const roFocused = random() < 0.43
  const uploads = 2 + Math.floor(random() * 7)
  const age = random()
  const under18 = age < 0.08
  const promotional = random() < 0.41
  return {
    id: 'demo-' + String(index + 2).padStart(3, '0'),
    ageBand: under18 ? 'Under 18' : age < 0.16 ? null : adultAgeBands[age < 0.47 ? 0 : age < 0.76 ? 1 : age < 0.89 ? 2 : age < 0.95 ? 3 : age < 0.985 ? 4 : 5],
    promotional: !under18 && promotional,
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

const totals = {
  event: demoEvent,
  contributors: profiles.length,
  match_contributors: profiles.length,
  matched_clips: profiles.reduce((sum, p) => sum + p.clips.length, 0),
  age_bands: ageBands.map(name => ({ name, value: profiles.filter(p => p.ageBand === name).length })),
  promotion: {
    opted_in: profiles.filter(p => p.promotional).length,
    romanian_artist_interest: profiles.filter(p => p.promotional &&
      p.clips.reduce((total, c) => total + (c.scene === 'ro' ? c.seconds : -c.seconds), 0) > 0).length,
  },
  minimum_group: 5,
}


export type AnalyticsMetric = 'contributors' | 'clips' | 'time'
export type AnalyticsRank = Rank & { artist?: string; clips: number; seconds: number }

export function getDemoAudience(genre: string, metric: AnalyticsMetric) {
  function rank(kind: 'genre' | 'artist' | 'track', limit: number) {
    const groups = new Map<string, { row: AnalyticsRank; people: Set<string> }>()
    for (const profile of profiles) {
      for (const clip of profile.clips) {
        if (genre && clip.genre.toLowerCase() !== genre) continue
        const artist = kind === 'track' ? clip.artist : undefined
        const name = kind === 'track' ? clip.track : kind === 'artist' ? clip.artist : clip.genre
        const key = JSON.stringify([artist, name])
        let group = groups.get(key)
        if (!group) {
          group = { row: { name, artist, value: 0, clips: 0, seconds: 0 }, people: new Set() }
          groups.set(key, group)
        }
        group.people.add(profile.id)
        group.row.clips++
        group.row.seconds += clip.seconds
      }
    }
    const field = metric === 'time' ? 'seconds' : metric === 'clips' ? 'clips' : 'value'
    return [...groups.values()].map(({ row, people }) => ({ ...row, value: people.size }))
      .sort((a, b) => b[field] - a[field] || a.name.localeCompare(b.name)).slice(0, limit)
  }
  return {
    ...totals,
    genre_options: [...new Set(genreByArtist)].sort().map(name => ({ id: name.toLowerCase(), name })),
    genres: rank('genre', 12),
    artists: rank('artist', 10),
    tracks: rank('track', 8),
  }
}
