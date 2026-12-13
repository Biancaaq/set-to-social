import { uploadPath } from '../eventLink'
import { localDev } from '../localDev'
import { useEffect, useRef, useState } from 'react'
import { PillLink } from './Pill'
import { usePath } from './navigation'
import { Link } from './router'
import './siteHeader.css'

type MenuItem = { to: string; title: string; text: string; icon: string }
type Menu = {
  label: string
  columns: { heading: string; items: MenuItem[] }[]
  promo?: { title: string; to: string; cta: string }
}

const MENUS: Menu[] = [
  {
    label: 'Product',
    columns: [
      {
        heading: 'For fans',
        items: [
          { to: uploadPath, title: 'Upload clips', text: 'Verify your email and send your clips. No app needed.', icon: '↑' },
          ...(!localDev ? [{ to: '/my-videos', title: 'My videos & Wrapped', text: 'Find your uploads and festival recap.', icon: '▶' }] : []),
          { to: '/events', title: 'Concert replay', text: 'Relive the night. Jump to any song, switch phones.', icon: '▶' },
          { to: '/w/festival', title: 'Sample Wrapped', text: 'See an example festival recap.', icon: '★' },
        ],
      },
      {
        heading: 'For staff',
        items: [
          { to: '/staff/footage', title: 'Upload', text: 'Add clips and see how each one is doing.', icon: '↑' },
          { to: '/staff/review', title: 'Select & Sync', text: 'Swipe, pick from a list, or let it choose.', icon: '⇆' },
          { to: '/staff/video', title: 'Video', text: 'Watch it, copy the caption, download it.', icon: '▶' },
          { to: '/staff', title: 'Organizer access', text: 'Sign in to run your event.', icon: '◉' },
        ],
      },
    ],
    promo: { title: 'New here? Follow a night at the festival.', to: '/#start', cta: 'Start here' },
  },
  {
    label: 'How it works',
    columns: [
      {
        heading: 'From the crowd',
        items: [
          { to: '/#upload', title: 'Collect', text: 'Fans scan a QR code and send their clips.', icon: '1' },
          { to: '/#sync', title: 'Sync', text: 'Each clip lands on the soundboard timeline.', icon: '2' },
        ],
      },
      {
        heading: 'To the feed',
        items: [
          { to: '/#cut', title: 'Cut', text: 'Best angles, cut on the beat, rendered in HD.', icon: '3' },
          { to: '/#wrapped', title: 'Wrapped', text: 'Every fan gets their own recap.', icon: '4' },
        ],
      },
    ],
  },
]

const Chevron = () => (
  <svg className="site-chevron" width="10" height="10" viewBox="0 0 10 10" aria-hidden>
    <path d="M2 3.5 5 6.5 8 3.5" fill="none" stroke="currentColor" strokeWidth="1.5" />
  </svg>
)

export function SiteHeader() {
  const [open, setOpen] = useState<number | null>(null)
  const [mobile, setMobile] = useState(false)
  const closeTimer = useRef<number | undefined>(undefined)
  const path = usePath()

  // Changing screens closes any open menu.
  const [lastPath, setLastPath] = useState(path)
  if (path !== lastPath) {
    setLastPath(path)
    setOpen(null)
    setMobile(false)
  }

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(null)
        setMobile(false)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  useEffect(() => {
    document.body.style.overflow = mobile ? 'hidden' : ''
  }, [mobile])

  // Clear at the top of the page; the frosted glass appears once the page scrolls.
  const [scrolled, setScrolled] = useState(false)
  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8)
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [path])

  // Hover opens at once and closes after a short pause, so moving the pointer from
  // the button down into the panel doesn't close it.
  const hoverOpen = (i: number) => {
    window.clearTimeout(closeTimer.current)
    setOpen(i)
  }
  const hoverClose = () => {
    closeTimer.current = window.setTimeout(() => setOpen(null), 160)
  }

  return (
    <header className={`site-header ${scrolled || mobile || open !== null ? 'is-scrolled' : ''}`}>
      <div className="site-header-glass" aria-hidden />
      <div className="site-header-bar">
        <Link to="/" className="site-logo" aria-label="SetToSocial home">
          SET<span>TO</span>SOCIAL
        </Link>

        <nav className="site-nav" aria-label="Main" onPointerLeave={hoverClose}>
          {MENUS.map((menu, i) => (
            <div key={menu.label} className="site-nav-item" onPointerEnter={() => hoverOpen(i)}>
              <button
                type="button"
                className="site-nav-link"
                aria-expanded={open === i}
                onClick={() => setOpen(open === i ? null : i)}
              >
                {menu.label}
                <Chevron />
              </button>
            </div>
          ))}
          <Link to="/#start" className="site-nav-link">
            Try it
          </Link>
          <Link to="/staff/review" className="site-nav-link">
            Select
          </Link>

          {open !== null && (
            <div className="site-mega" onPointerEnter={() => hoverOpen(open)}>
              {MENUS[open].columns.map((col) => (
                <div key={col.heading} className="site-mega-col">
                  <p className="site-mega-heading">{col.heading}</p>
                  {col.items.map((item) => (
                    <Link key={item.to} to={item.to} className="site-mega-item">
                      <span className="site-mega-icon" aria-hidden>
                        {item.icon}
                      </span>
                      <span>
                        <strong>{item.title}</strong>
                        <small>{item.text}</small>
                      </span>
                    </Link>
                  ))}
                </div>
              ))}
              {MENUS[open].promo && (
                <Link to={MENUS[open].promo!.to} className="site-mega-promo">
                  <span className="display">{MENUS[open].promo!.title}</span>
                  <span className="pill pill-ghost pill-sm">{MENUS[open].promo!.cta}</span>
                </Link>
              )}
            </div>
          )}
        </nav>

        <div className="site-actions">
          <PillLink to={uploadPath} variant="ghost" className="site-hide-s">
            Upload clips
          </PillLink>
          <PillLink to="/staff">{localDev ? 'Local staff' : 'Staff login'}</PillLink>
          <button
            type="button"
            className="site-burger"
            aria-label={mobile ? 'Close menu' : 'Open menu'}
            aria-expanded={mobile}
            onClick={() => setMobile(!mobile)}
          >
            <span />
            <span />
          </button>
        </div>
      </div>

      {mobile && (
        <div className="site-sheet">
          {MENUS.map((menu) => (
            <div key={menu.label}>
              <p className="site-mega-heading">{menu.label}</p>
              {menu.columns.flatMap((col) => col.items).map((item) => (
                <Link key={item.to} to={item.to} className="site-sheet-link display">
                  {item.title}
                </Link>
              ))}
            </div>
          ))}
        </div>
      )}
    </header>
  )
}
