import type { ReactNode } from 'react';

interface RegionProps {
  title: string;
  /** Short reference shown before the title, e.g. "1.2". */
  index?: string;
  meta?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
  id?: string;
}

/** A functional region of a workspace: flat surface, hairline border, single header row. */
export function Region({ title, index, meta, actions, children, className = '', bodyClassName = '', id }: RegionProps) {
  const headingId = id ? `${id}-title` : undefined;
  return (
    <section id={id} aria-labelledby={headingId} className={`flex min-w-0 flex-col border border-line bg-surface ${className}`}>
      <header className="flex min-h-9 flex-wrap items-center justify-between gap-x-3 gap-y-1 border-b border-line px-3 py-1.5">
        <div className="flex min-w-0 items-baseline gap-2">
          {index ? <span className="num text-2xs text-faint">{index}</span> : null}
          <h2 id={headingId} className="text-xs font-semibold tracking-[0.04em] text-ink uppercase">
            {title}
          </h2>
          {meta ? <div className="min-w-0 truncate text-xs text-muted">{meta}</div> : null}
        </div>
        {actions ? <div className="flex items-center gap-1.5">{actions}</div> : null}
      </header>
      <div className={`min-w-0 flex-1 ${bodyClassName}`}>{children}</div>
    </section>
  );
}

/** Sub-heading inside a region body. */
export function SubHeading({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-2 pb-1.5">
      <h3 className="label-caps">{children}</h3>
      {aside}
    </div>
  );
}
