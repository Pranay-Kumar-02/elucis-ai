/** One paper slip of the scene: x, y, width, height, tilt, opacity and its place in the drift. */
const SLIPS = [
  [18, 40, 58, 34, -9, 0.55, -0.4],
  [40, 128, 64, 38, 6, 0.7, -1.6],
  [10, 212, 54, 32, -4, 0.45, -2.4],
  [112, 70, 52, 30, 11, 0.75, -0.9],
  [124, 190, 56, 32, -12, 0.6, -3],
  [188, 112, 44, 26, -6, 0.85, -1.2],
  [200, 168, 40, 24, 8, 0.8, -2],
  [250, 136, 32, 20, -3, 0.9, -0.2],
  [84, 250, 46, 28, 7, 0.4, -2.8],
  [70, 14, 44, 26, -14, 0.4, -1.9],
] as const;

/**
 * The product in one picture: slips of feedback drift into a lens and leave it as a single
 * marigold beam. Decorative, so hidden from assistive technology; still without motion.
 */
export function LensScene({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 640 300" aria-hidden className={className} data-testid="lens-scene">
      <defs>
        <linearGradient id="lens-beam" x1="0" x2="1">
          <stop offset="0" stopColor="#f4c35a" />
          <stop offset="1" stopColor="#e3a51a" stopOpacity="0" />
        </linearGradient>
        <linearGradient id="lens-glass" x1="0" x2="1">
          <stop offset="0" stopColor="#cfe6ea" stopOpacity=".28" />
          <stop offset=".5" stopColor="#cfe6ea" stopOpacity=".06" />
          <stop offset="1" stopColor="#cfe6ea" stopOpacity=".22" />
        </linearGradient>
        <filter id="lens-blur" x="-20%" y="-200%" width="140%" height="500%">
          <feGaussianBlur stdDeviation="9" />
        </filter>
      </defs>
      {SLIPS.map(([x, y, width, height, tilt, opacity, delay]) => (
        <g
          key={`${String(x)}-${String(y)}`}
          className="animate-slip"
          style={{ animationDelay: `${String(delay)}s` }}
        >
          <g
            transform={`rotate(${String(tilt)} ${String(x + width / 2)} ${String(y + height / 2)})`}
            opacity={opacity}
          >
            <rect
              x={x}
              y={y}
              width={width}
              height={height}
              rx="4"
              fill="#e8eeec"
              stroke="#fff"
              strokeOpacity=".25"
            />
            <path
              d={`M${String(x + 8)} ${String(y + height * 0.38)}h${String(width * 0.6)}M${String(x + 8)} ${String(y + height * 0.66)}h${String(width * 0.4)}`}
              stroke="#0f1e26"
              strokeOpacity=".35"
              strokeWidth="2"
              strokeLinecap="round"
            />
          </g>
        </g>
      ))}
      <g className="animate-beam" fill="url(#lens-beam)">
        <polygon points="372,128 372,172 640,153 640,147" filter="url(#lens-blur)" />
        <polygon points="372,140 372,160 640,151.5 640,148.5" />
      </g>
      <ellipse
        cx="352"
        cy="150"
        rx="24"
        ry="118"
        fill="url(#lens-glass)"
        stroke="#cfe6ea"
        strokeOpacity=".45"
        strokeWidth="1.2"
      />
      <path
        d="M344 46Q336 150 344 254"
        fill="none"
        stroke="#fff"
        strokeOpacity=".5"
        strokeWidth="1.5"
      />
    </svg>
  );
}
