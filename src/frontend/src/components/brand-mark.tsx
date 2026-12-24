// Same drawing as public/favicon.svg.
export function BrandMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" fill="none" className={className} aria-hidden>
      <rect x="13" y="2" width="16" height="21" rx="3" fill="#ff9db8" />
      <rect x="8" y="4.5" width="16" height="21" rx="3" fill="#ffd84a" />
      <rect
        x="3"
        y="7"
        width="16"
        height="22"
        rx="3"
        fill="#ffffff"
        stroke="#0b7480"
        strokeWidth="2"
      />
      <path d="M7 13h4M7 18h8M7 23h8" stroke="#0b7480" strokeWidth="2" strokeLinecap="round" />
    </svg>
  )
}
