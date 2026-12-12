import type { ButtonHTMLAttributes } from 'react'
import './googleButton.css'

type Props = Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'children' | 'type'> & {
  busy?: boolean
}

export function GoogleButton({ busy = false, disabled, className = '', ...props }: Props) {
  return (
    <button {...props} type="button" className={`google-button ${className}`.trim()}
      disabled={disabled || busy} aria-busy={busy || undefined}>
      <img src="/brand/google-g.png" width="18" height="18" alt="" />
      <span>{busy ? 'Connecting…' : 'Continue with Google'}</span>
    </button>
  )
}
