import { useId, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes } from "react";

import { cn } from "@/lib/cn";

const CONTROL =
  "w-full rounded-xl border border-white/10 bg-ink-900/70 px-3 text-sm text-mist-100 " +
  "placeholder:text-mist-600 transition focus-visible:outline-2 focus-visible:outline-offset-2 " +
  "focus-visible:outline-accent-400 disabled:cursor-not-allowed disabled:opacity-60";

export function Input({ className, ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return <input className={cn(CONTROL, "h-10", className)} {...props} />;
}

export function Select({
  className,
  children,
  ...props
}: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select className={cn(CONTROL, "h-10 pr-8", className)} {...props}>
      {children}
    </select>
  );
}

interface FieldProps {
  label: string;
  hint?: ReactNode;
  error?: string | null;
  htmlFor?: string;
  children: ReactNode;
}

export function Field({ label, hint, error, htmlFor, children }: FieldProps) {
  const generated = useId();
  const id = htmlFor ?? generated;

  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-xs font-medium text-mist-400">
        {label}
      </label>
      {children}
      {error ? (
        <p role="alert" className="text-xs leading-relaxed text-critical-300">
          {error}
        </p>
      ) : hint ? (
        <p className="text-xs leading-relaxed text-mist-600">{hint}</p>
      ) : null}
    </div>
  );
}
