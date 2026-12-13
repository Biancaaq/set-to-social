import { uploadPath } from '../eventLink'
import { localDev } from '../localDev'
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
        {!localDev && <Link to="/my-videos">My videos</Link>}
        <Link to="/w/festival">Sample Wrapped</Link>
        <Link to="/staff/footage">Staff upload</Link>
        <Link to="/staff/review">Select segments</Link>
        <Link to="/staff">Organizer access</Link>
      </nav>
    </footer>
  )
}
