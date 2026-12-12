import { useId, type ReactNode } from 'react'

/** Small marks for the programs a video can go to. Decorative: the name is always beside them. */
function Logo({ children }: { children: ReactNode }) {
  return (
    <svg className="brand-logo" viewBox="0 0 24 24" aria-hidden focusable="false">
      {children}
    </svg>
  )
}

export function InstagramLogo() {
  const gradient = useId()
  return (
    <Logo>
      <defs>
        <linearGradient id={gradient} x1="0" y1="1" x2="1" y2="0">
          <stop offset="0" stopColor="#feda75" />
          <stop offset="0.3" stopColor="#fa7e1e" />
          <stop offset="0.55" stopColor="#d62976" />
          <stop offset="0.8" stopColor="#962fbf" />
          <stop offset="1" stopColor="#4f5bd5" />
        </linearGradient>
      </defs>
      <rect width="24" height="24" rx="6.5" fill={`url(#${gradient})`} />
      <g fill="none" stroke="#fff" strokeWidth="1.8">
        <rect x="4.5" y="4.5" width="15" height="15" rx="4.5" />
        <circle cx="12" cy="12" r="3.6" />
      </g>
      <circle cx="16.4" cy="7.6" r="1.15" fill="#fff" />
    </Logo>
  )
}

const NOTE = 'M13 4h2.7c.3 2.200 1.700 3.6 3.800 3.800v2.700c-1.400 0-2.700-.4-3.800-1.200v5.600a5 5 0 1 1-5-5c.3 0 .5 0 .8.1v2.800a2.300 2.300 0 1 0 1.500 2.100z'

export function TikTokLogo() {
  return (
    <Logo>
      <rect width="24" height="24" rx="6.5" fill="#010101" />
      <path d={NOTE} fill="#25f4ee" transform="translate(-0.7 -0.5)" />
      <path d={NOTE} fill="#fe2c55" transform="translate(0.7 0.5)" />
      <path d={NOTE} fill="#fff" />
    </Logo>
  )
}

export function PremiereLogo() {
  return (
    <Logo>
      <rect width="24" height="24" rx="5" fill="#00005b" />
      <text x="12" y="16.5" textAnchor="middle" fontSize="12.5" fontWeight="700" fill="#9999ff" fontFamily="Arial, sans-serif">
        Pr
      </text>
    </Logo>
  )
}

export function DaVinciLogo() {
  // Three drops around the middle, each the last one turned a third of the way.
  const drop = 'M12 10.6c-2-1.600-3.300-3-3.300-4.600a3.300 3.300 0 0 1 6.600 0c0 1.600-1.300 3-3.3 4.600z'
  return (
    <Logo>
      <rect width="24" height="24" rx="5" fill="#1d1f2b" />
      <path d={drop} fill="#35b6f0" />
      <path d={drop} fill="#8fd43c" transform="rotate(120 12 12.6)" />
      <path d={drop} fill="#f4525a" transform="rotate(240 12 12.6)" />
    </Logo>
  )
}
