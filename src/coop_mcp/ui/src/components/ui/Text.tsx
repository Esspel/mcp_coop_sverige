import { ReactNode } from 'react';

export interface TextProps {
  children: ReactNode;
  className?: string;
  size?: 'xs' | 'sm' | 'base' | 'lg' | 'xl' | '2xl';
  weight?: 'normal' | 'medium' | 'semibold' | 'bold';
  color?: 'default' | 'muted' | 'primary' | 'secondary';
  as?: 'p' | 'span' | 'div' | 'h1' | 'h2' | 'h3' | 'h4' | 'h5' | 'h6';
  id?: string;
}

export function Text({
  children,
  className = '',
  size = 'base',
  weight = 'normal',
  color = 'default',
  as: Component = 'p',
  id,
}: TextProps) {
  const sizeClasses = {
    xs: 'text-xs',
    sm: 'text-sm',
    base: 'text-base',
    lg: 'text-lg',
    xl: 'text-xl',
    '2xl': 'text-2xl',
  };

  const weightClasses = {
    normal: 'font-normal',
    medium: 'font-medium',
    semibold: 'font-semibold',
    // CDS ID26: header bold is 700 (spec section 5.3). 'bold' = 700.
    bold: 'font-bold',
  };

  // Coop tokens, not generic gray/blue (blue primary was the wrong brand).
  const colorClasses = {
    default: 'text-[var(--color-text-primary)]',
    muted: 'text-[var(--color-text-tertiary)]',
    primary: 'text-[var(--cds-semantic-color-text-highlight)]',
    secondary: 'text-[var(--color-text-secondary)]',
  };

  return (
    <Component
      id={id}
      className={`${sizeClasses[size]} ${weightClasses[weight]} ${colorClasses[color]} ${className}`}
    >
      {children}
    </Component>
  );
}