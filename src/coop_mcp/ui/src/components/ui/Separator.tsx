export interface SeparatorProps {
  className?: string;
  orientation?: 'horizontal' | 'vertical';
}

export function Separator({ className = '', orientation = 'horizontal' }: SeparatorProps) {
  if (orientation === 'vertical') {
    return <div className={`h-full w-px bg-[var(--color-border-light)] ${className}`} role="separator" />;
  }
  return <hr className={`border-[var(--color-border-light)] ${className}`} role="separator" />;
}