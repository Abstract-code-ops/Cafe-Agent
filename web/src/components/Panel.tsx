import type { ReactNode } from "react";

export function Panel({ title, hint, right, children }: { title: string; hint?: string; right?: ReactNode; children: ReactNode }) {
  return (
    <section className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-2xl border border-line bg-card/70 shadow-sm">
      <header className="flex items-baseline justify-between gap-3 border-b border-line px-4 py-3">
        <div>
          <h2 className="text-sm font-semibold tracking-wide">{title}</h2>
          {hint && <p className="text-xs text-muted">{hint}</p>}
        </div>
        {right}
      </header>
      {children}
    </section>
  );
}
