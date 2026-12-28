interface BeGraphinoLogoProps {
  className?: string;
}

/**
 * Unboxed geometric SVG mark representing BeGraphino's directed workflow graph
 * and deterministic verification/governance termination nodes.
 */
export function BeGraphinoLogo({ className = 'h-6 w-6' }: BeGraphinoLogoProps) {
  return (
    <svg
      viewBox="0 0 32 32"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-label="BeGraphino geometric graph mark"
      role="img"
    >
      <path
        d="M4 9H14.5M14.5 9L25.5 5M14.5 9L25.5 16M4 23H14.5M14.5 23L25.5 16M14.5 23L25.5 27"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="square"
      />
      <circle cx="4" cy="9" r="2.25" fill="currentColor" />
      <circle cx="4" cy="23" r="2.25" fill="currentColor" />
      <rect x="12.5" y="7" width="4" height="4" fill="#047857" />
      <rect x="12.5" y="21" width="4" height="4" fill="currentColor" />
      <circle cx="25.5" cy="5" r="2.25" fill="currentColor" />
      <circle cx="25.5" cy="16" r="2.5" fill="#B45309" />
      <circle cx="25.5" cy="27" r="2.25" fill="#BE123C" />
    </svg>
  );
}
