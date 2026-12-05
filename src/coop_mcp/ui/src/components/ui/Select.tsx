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
      className={`flex items-center justify-between w-full px-4 py-2 text-sm bg-white border border-gray-300 rounded-md shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 disabled:opacity-50 ${className}`}
      aria-haspopup="listbox"
    >
      <span>{children || placeholder}</span>
      <svg className="w-4 h-4 ml-2 text-gray-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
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
      className={`absolute z-50 min-w-[200px] max-h-96 overflow-auto bg-white border border-gray-200 rounded-md shadow-lg py-1 ${className}`}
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
      className={`px-4 py-2 text-sm cursor-pointer hover:bg-gray-100 disabled:opacity-50 ${selected ? 'bg-blue-50 text-blue-600' : ''} ${className}`}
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
  return <hr className={`border-gray-200 my-1 ${className}`} />;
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