import offsets from './paris.csv?raw'
import type { Concert, ConcertCard, Group } from './api'

const artist = 'The Weeknd'
const groups: Group[] = []
const titles = new Map<number, string>()
export const parisSources = new Map<string, string>()

for (const row of offsets.trim().split(/\r?\n/).slice(1)) {
  const [file, , , duration, , offset] = row.split(',')
  const folder = file.split('/')[0]
  const id = Number(folder.slice(0, 2))
  let group = groups.find(g => g.id === id)
  if (!group) {
    group = { id, started_at: null, duration: 0, clips: [] }
    groups.push(group)
    titles.set(id, folder.slice(3).replaceAll('-', ' '))
  }
  const key = 'paris/' + file
  parisSources.set(key, '/arena/' + key)
  group.duration = Math.max(group.duration, Number(offset) + Number(duration))
  group.clips.push({
    id: key, camera: group.clips.length + 1, duration: Number(duration), offset: Number(offset),
    credit: null, rate: 1, nudge: 0, confidence: 1,
  })
}

// Match the Paris preview's shared intervals so every angle is available from the first frame.
export const paris: Concert = {
  event: { name: 'Paris · Stade de France', hashtag: 'paris-2026' },
  groups,
  segments: groups.map(({ id, clips }) => ({
    id, group: id, artist, title: titles.get(id) ?? null,
    start: Math.max(...clips.map(c => c.offset)),
    end: Math.min(...clips.map(c => c.offset + c.duration)),
  })),
  artists: [{ name: artist, songs: groups.map(g => g.id) }],
}

export const parisCard: ConcertCard = {
  ...paris.event, artists: [artist], songs: groups.length, cameras: parisSources.size,
  duration: paris.segments.reduce((total, s) => total + s.end - s.start, 0),
}
