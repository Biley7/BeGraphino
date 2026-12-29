import type { ComponentPropsWithRef, ReactNode } from 'react';

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'approve';
type Size = 'sm' | 'md';

interface ButtonProps extends ComponentPropsWithRef<'button'> {
  variant?: Variant;
  size?: Size;
  loading?: boolean;
  icon?: ReactNode;
}

const VARIANT: Record<Variant, string> = {
  primary: 'bg-ink text-white border border-ink hover:bg-ink-2 hover:border-ink-2',
  secondary: 'bg-surface text-ink border border-line-strong hover:bg-subtle hover:border-faint',
  ghost: 'bg-transparent text-ink-2 border border-transparent hover:bg-subtle hover:text-ink',
  danger: 'bg-surface text-block border border-block-line hover:bg-block-bg hover:border-block',
  approve: 'bg-pass text-white border border-pass hover:brightness-110',
};

const SIZE: Record<Size, string> = {
  sm: 'h-7 px-2.5 text-xs gap-1.5',
  md: 'h-8 px-3 text-sm gap-2',
};

export function Spinner({ className = '' }: { className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={`inline-block h-3 w-3 animate-spin-slow rounded-full border-[1.5px] border-current border-r-transparent ${className}`}
    />
  );
}

export function Button({
  variant = 'secondary',
  size = 'md',
  loading = false,
  icon,
  disabled,
  className = '',
  children,
  type = 'button',
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={`inline-flex shrink-0 items-center justify-center rounded-xs font-medium whitespace-nowrap transition-colors duration-100 disabled:opacity-45 ${VARIANT[variant]} ${SIZE[size]} ${className}`}
      {...rest}
    >
      {loading ? <Spinner /> : icon}
      {children}
    </button>
  );
}
