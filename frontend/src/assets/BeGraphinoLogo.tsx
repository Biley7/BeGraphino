interface BeGraphinoLogoProps {
  className?: string;
}

/**
 * BeGraphino mark: two input nodes fan into a compiled graph whose single exit passes through a
 * square verification gate. Geometric, unboxed, legible at 16px.
 */
export function BeGraphinoLogo({ className = 'h-6 w-6' }: BeGraphinoLogoProps) {
  return (
    <svg viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg" className={className} role="img" aria-label="BeGraphino">
      <path d="M5 8L14 16M5 24L14 16M14 16H21" stroke="currentColor" strokeWidth="2" strokeLinecap="square" />
      <path d="M14 16L19 7.5M14 16L19 24.5" stroke="currentColor" strokeWidth="1.25" strokeLinecap="square" opacity="0.45" />
      <circle cx="5" cy="8" r="2.5" fill="currentColor" />
      <circle cx="5" cy="24" r="2.5" fill="currentColor" />
      <circle cx="14" cy="16" r="3" fill="currentColor" />
      <circle cx="19.5" cy="7" r="1.75" fill="currentColor" opacity="0.45" />
      <circle cx="19.5" cy="25" r="1.75" fill="currentColor" opacity="0.45" />
      <rect x="21.5" y="12.5" width="7" height="7" stroke="#047857" strokeWidth="2" />
      <rect x="24" y="15" width="2" height="2" fill="#047857" />
    </svg>
  );
}
