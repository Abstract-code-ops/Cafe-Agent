// One stroke icon set (24px grid, 2px stroke, round joins), drawn here instead of glyphs.
const PATHS = {
  check: "M5 12.5l4.5 4.5L19 7.5",
  x: "M6.5 6.5l11 11M17.5 6.5l-11 11",
  alert: "M12 7.5v6M12 17h.01",
  pending: "M12 8v4l2.5 2.5",
  back: "M15 5l-7 7 7 7",
  play: "M8 5.5v13l10.5-6.5z",
  pause: "M8.5 5.5v13M15.5 5.5v13",
  skip: "M6 5.5v13l9-6.5zM18 5.5v13",
  mic: "M12 3.5a3 3 0 0 1 3 3V12a3 3 0 0 1-6 0V6.5a3 3 0 0 1 3-3zM5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v2.5",
  micOff: "M4 4l16 16M9 9v3a3 3 0 0 0 5.1 2.1M15 11V6.5a3 3 0 0 0-5.7-1.3M5.5 11.5a6.5 6.5 0 0 0 10.8 4.9M18.5 11.5a6.4 6.4 0 0 1-.6 2.7M12 18v2.5",
  hangUp: "M3.5 14.5c4.7-4.2 12.3-4.2 17 0l-1.8 2.6-3.3-1.3-.4-2.4a11 11 0 0 0-6 0l-.4 2.4-3.3 1.3z",
  chevron: "M7 10l5 5 5-5",
  volume: "M4.5 9.5h3l4-3.5v12l-4-3.5h-3zM15.5 9a4 4 0 0 1 0 6",
  menu: "M4 5.5h6a2 2 0 0 1 2 2v12a2 2 0 0 0-2-2H4zM20 5.5h-6a2 2 0 0 0-2 2v12a2 2 0 0 1 2-2h6z",
  close: "M6.5 6.5l11 11M17.5 6.5l-11 11",
  record: "M12 12h.01",
  stop: "M7 7h10v10H7z",
  download: "M12 4.5v11M7.5 11l4.5 4.5 4.5-4.5M5 19.5h14",
  trash: "M4.5 7h15M9.5 7V4.5h5V7M6.5 7l1 12.5h9l1-12.5M10 10.5v6M14 10.5v6",
  undo: "M9 7.5L5 11.5l4 4M5.5 11.5h9a4.5 4.5 0 0 1 0 9H12",
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name, className = "size-4", label }: { name: IconName; className?: string; label?: string }) {
  const filled = name === "play" || name === "skip" || name === "stop";
  return (
    <svg
      viewBox="0 0 24 24"
      className={className}
      fill={filled ? "currentColor" : "none"}
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      {name === "pending" && <circle cx="12" cy="12" r="8.5" />}
      {name === "alert" && <path d="M12 3.5l9.5 16.5h-19z" />}
      {name === "record" && <circle cx="12" cy="12" r="6" fill="currentColor" stroke="none" />}
      <path d={PATHS[name]} />
    </svg>
  );
}
