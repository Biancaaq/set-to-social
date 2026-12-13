import { uploadPath } from '../eventLink'
import { Link } from './router'
import './siteFooter.css'

export function SiteFooter() {
  return (
    <footer className="site-footer wrap">
      <Link to="/" className="site-logo" aria-label="SetToSocial home">
        SET<span>TO</span>SOCIAL
      </Link>
      <nav aria-label="Footer">
        <Link to={uploadPath}>Upload clips</Link>
        <Link to="/w/festival">Wrapped</Link>
        <Link to="/staff/footage">Footage</Link>
        <Link to="/staff/review">Review</Link>
        <Link to="/staff">Organizer access</Link>
      </nav>
    </footer>
  )
}
