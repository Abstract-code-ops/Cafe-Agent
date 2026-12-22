import type { ReactNode } from "react";

export function Panel({ title, hint, right, children, labelledBy }: {
  title: string; hint?: string; right?: ReactNode; children: ReactNode; labelledBy?: string;
}) {
  const id = labelledBy ?? `panel-${title.toLowerCase().replace(/\W+/g, "-")}`;
  return (
    <section aria-labelledby={id} className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-line bg-surface">
      <header className="flex items-start justify-between gap-3 border-b border-line px-4 py-3">
        <div>
          <h2 id={id} className="text-sm font-semibold">{title}</h2>
          {hint && <p className="text-xs text-muted">{hint}</p>}
        </div>
        {right}
      </header>
      {children}
    </section>
  );
}
