import type { ButtonHTMLAttributes, ReactNode } from "react";

import { cn } from "@/lib/cn";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";
export type ButtonSize = "sm" | "md";

const BASE =
  // Colors transition on hover, but opacity does not: an animating opacity while a
  // button switches from disabled (50%) to enabled would make text contrast fail
  // mid-transition. Disabled buttons are exempt from WCAG 1.4.3, enabled ones are not.
  "al-focus inline-flex items-center justify-center gap-2 rounded-xl font-semibold transition-colors " +
  "disabled:cursor-not-allowed disabled:opacity-50";

const VARIANTS: Record<ButtonVariant, string> = {
  primary:
    "bg-accent-400 text-ink-950 shadow-[0_10px_30px_-12px_rgb(69_224_198/0.65)] hover:bg-accent-300",
  secondary:
    "border border-white/10 bg-white/[0.04] text-mist-200 hover:border-accent-400/40 hover:bg-white/[0.07] hover:text-mist-50",
  ghost: "text-mist-300 hover:bg-white/[0.06] hover:text-mist-50",
  danger:
    "bg-critical-500 text-ink-950 shadow-[0_10px_30px_-12px_rgb(229_72_97/0.6)] hover:bg-critical-400",
};

const SIZES: Record<ButtonSize, string> = {
  sm: "h-8 px-3 text-xs",
  md: "h-10 px-4 text-sm",
};

export function buttonClass(
  variant: ButtonVariant = "secondary",
  size: ButtonSize = "md",
  className?: string,
): string {
  return cn(BASE, VARIANTS[variant], SIZES[size], className);
}

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  icon?: ReactNode;
}

export function Button({
  variant = "secondary",
  size = "md",
  icon,
  className,
  children,
  type = "button",
  ...rest
}: ButtonProps) {
  return (
    <button type={type} className={buttonClass(variant, size, className)} {...rest}>
      {icon}
      {children}
    </button>
  );
}
