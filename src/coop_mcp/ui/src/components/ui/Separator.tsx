import { ReactNode } from 'react';

export interface SeparatorProps {
  className?: string;
  orientation?: 'horizontal' | 'vertical';
}

export function Separator({ className = '', orientation = 'horizontal' }: SeparatorProps) {
  if (orientation === 'vertical') {
    return <div className={`h-full w-px bg-gray-200 dark:bg-gray-700 ${className}`} role="separator" />;
  }
  return <hr className={`border-gray-200 dark:border-gray-700 ${className}`} role="separator" />;
}