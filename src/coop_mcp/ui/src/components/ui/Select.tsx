import { ReactNode, forwardRef, useState, useEffect, useRef } from 'react';

export interface SelectProps {
  children: ReactNode;
  value?: string;
  onValueChange?: (value: string) => void;
  className?: string;
}

export const Select = forwardRef<HTMLDivElement, SelectProps>(({ children, className = '' }, ref) => {
  return <div ref={ref} className={`relative ${className}`}>{children}</div>;
});

Select.displayName = 'Select';

export interface SelectTriggerProps {
  children?: ReactNode;
  placeholder?: string;
  className?: string;
  disabled?: boolean;
}

export const SelectTrigger = forwardRef<HTMLButtonElement, SelectTriggerProps>(({ children, placeholder, className = '', disabled = false }, ref) => {
  return (
    <button
      ref={ref}
      type="button"
      disabled={disabled}
      className={`flex min-h-[max(var(--cds-sizing-md),44px)] items-center justify-between w-full px-4 py-2 text-sm bg-[var(--color-bg-secondary)] text-[var(--color-text-primary)] border border-[var(--color-border-medium)] rounded-md focus-visible:outline-2 focus-visible:outline-[var(--color-border-focus)] disabled:opacity-50 ${className}`}
      aria-haspopup="listbox"
    >
      <span>{children || placeholder}</span>
      <svg aria-hidden="true" className="w-4 h-4 ml-2 text-[var(--color-text-secondary)]" fill="none" stroke="currentColor" viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
      </svg>
    </button>
  );
});

SelectTrigger.displayName = 'SelectTrigger';

export interface SelectContentProps {
  children: ReactNode;
  className?: string;
}

export const SelectContent = forwardRef<HTMLDivElement, SelectContentProps>(({ children, className = '' }, _ref) => {
  const [isOpen, setIsOpen] = useState(false);
  const [position, setPosition] = useState({ top: 0, left: 0 });
  const triggerRef = useRef<HTMLButtonElement>(null);
  const contentRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (isOpen) {
      const trigger = triggerRef.current;
      if (trigger) {
        const rect = trigger.getBoundingClientRect();
        setPosition({ top: rect.bottom + window.scrollY, left: rect.left + window.scrollX });
      }
      document.addEventListener('mousedown', handleClickOutside);
    }
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, [isOpen]);

  const handleClickOutside = (event: MouseEvent) => {
    if (contentRef.current && !contentRef.current.contains(event.target as Node)) {
      setIsOpen(false);
    }
  };

  if (!isOpen) return null;

  return (
    <div
      ref={contentRef}
      className={`absolute z-50 min-w-[200px] max-h-96 overflow-auto bg-[var(--color-bg-secondary)] border border-[var(--color-border-light)] rounded-md shadow-lg py-1 ${className}`}
      style={{ top: position.top, left: position.left }}
      role="listbox"
    >
      {children}
    </div>
  );
});

SelectContent.displayName = 'SelectContent';

export interface SelectItemProps {
  value: string;
  children: ReactNode;
  disabled?: boolean;
  className?: string;
}

export const SelectItem = forwardRef<HTMLDivElement, SelectItemProps>(({ children, disabled = false, className = '' }, ref) => {
  const [selected, setSelected] = useState(false);
  const handleClick = () => {
    if (!disabled) {
      setSelected(!selected);
    }
  };

  return (
    <div
      ref={ref}
      role="option"
      aria-selected={selected}
      aria-disabled={disabled}
      className={`px-4 py-2 text-sm cursor-pointer hover:bg-[var(--color-bg-tertiary)] disabled:opacity-50 ${selected ? 'bg-[var(--color-bg-tertiary)] text-[var(--cds-semantic-color-text-highlight)]' : ''} ${className}`}
      onClick={handleClick}
    >
      {children}
    </div>
  );
});

SelectItem.displayName = 'SelectItem';

export interface SelectSeparatorProps {
  className?: string;
}

export function SelectSeparator({ className = '' }: SelectSeparatorProps) {
  return <hr className={`border-[var(--color-border-light)] my-1 ${className}`} />;
}

export interface SelectScrollUpButtonProps {
  className?: string;
}

export function SelectScrollUpButton({ className = '' }: SelectScrollUpButtonProps) {
  return <div className={`flex items-center justify-center py-1 ${className}`}>▲</div>;
}

export interface SelectScrollDownButtonProps {
  className?: string;
}

export function SelectScrollDownButton({ className = '' }: SelectScrollDownButtonProps) {
  return <div className={`flex items-center justify-center py-1 ${className}`}>▼</div>;
}