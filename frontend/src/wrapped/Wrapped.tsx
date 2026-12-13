import { demoWrapped } from '../audience/demoAudience'
import { sharedFavoriteCard, topArtistsCard, topTracksCard, type WrappedCard } from './WrappedCards'
import { WrappedStory } from './WrappedStory'

const DEMO_CARDS: WrappedCard[] = [
  {
    label: 'Your night in numbers',
    bg: 'var(--violet)',
    ink: '#fff',
    body: <>
      <p className="wr-kicker">Your night in numbers</p>
      <p className="display wr-hero-stat">{demoWrapped.clip_count}</p>
      <h2 className="display wr-title">Clips filmed</h2>
      <p className="wr-text">Here is how your festival could look, one clip at a time.</p>
      <p className="wr-micro">This example uses fictional fans, uploads and matches.</p>
    </>,
  },
  topArtistsCard(demoWrapped.artists),
  ...(demoWrapped.shared_favorite ? [sharedFavoriteCard(demoWrapped.shared_favorite)] : []),
  topTracksCard(demoWrapped.tracks, true),
]

export default function Wrapped() {
  return <WrappedStory cards={DEMO_CARDS} title="Beach, Please! 2026" subtitle="Example fan recap" sample />
}
