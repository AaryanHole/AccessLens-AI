import type { ReactNode } from "react";

import { cn } from "@/lib/cn";

interface CardProps {
  title?: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  className?: string;
  bodyClassName?: string;
  children?: ReactNode;
}

export function Card({ title, description, actions, className, bodyClassName, children }: CardProps) {
  const hasHeader = title !== undefined || description !== undefined || actions !== undefined;

  return (
    <section
      className={cn(
        "relative overflow-hidden rounded-2xl border border-white/[0.07] bg-ink-850/80",
        "shadow-[0_1px_0_0_rgb(255_255_255/0.04)_inset,0_24px_60px_-40px_rgb(0_0_0/0.9)] backdrop-blur",
        className,
      )}
    >
      {hasHeader ? (
        <header className="flex flex-wrap items-start justify-between gap-3 border-b border-white/[0.06] px-5 py-4">
          <div className="min-w-0">
            {title !== undefined ? (
              <h2 className="text-sm font-semibold tracking-tight text-mist-50">{title}</h2>
            ) : null}
            {description !== undefined ? (
              <p className="mt-1 text-xs leading-relaxed text-mist-500">{description}</p>
            ) : null}
          </div>
          {actions !== undefined ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
        </header>
      ) : null}
      <div className={cn("px-5 py-4", bodyClassName)}>{children}</div>
    </section>
  );
}
