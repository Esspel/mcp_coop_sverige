import { ReactNode, forwardRef, useState, useRef, useEffect } from 'react';

export interface SelectProps {
  children: ReactNode;
  value?: string;
  onValueChange?: (value: string) => void;
  className?: string;
}

export const Select = forwardRef<HTMLDivElement, SelectProps>(({ children, value, onValueChange, className = '' }, ref) => {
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

export interface SelectValueProps {
  placeholder?: string;
  className?: string;
}

export function SelectValue({ placeholder, className = '' }: SelectValueProps) {
  return <span className={className}>{placeholder}</span>;
}

export interface SelectContentProps {
  children: ReactNode;
  className?: string;
  position?: 'popper' | 'inline';
}

export function SelectContent({ children, className = '', position = 'popper' }: SelectContentProps) {
  return (
    <div className={`absolute z-10 w-full mt-1 max-h-60 overflow-auto bg-white border border-gray-300 rounded-md shadow-lg ${className}`} role="listbox">
      {children}
    </div>
  );
}

export interface SelectItemProps {
  value: string;
  children: ReactNode;
  disabled?: boolean;
  className?: string;
}

export const SelectItem = forwardRef<HTMLLIElement, SelectItemProps>(({ value, children, disabled = false, className = '' }, ref) => {
  const [selected, setSelected] = useState(false);

  const handleClick = () => {
    if (!disabled) {
      setSelected(!selected);
      // This would typically trigger the parent Select's onValueChange
    }
  };

  return (
    <li
      ref={ref}
      role="option"
      aria-selected={selected}
      aria-disabled={disabled}
      onClick={handleClick}
      className={`px-4 py-2 text-sm cursor-pointer ${disabled ? 'opacity-50 cursor-not-allowed' : 'hover:bg-gray-100'} ${selected ? 'bg-blue-100 text-blue-900' : 'text-gray-900'} ${className}`}
    >
      {children}
    </li>
  );
});

SelectItem.displayName = 'SelectItem';

export interface SelectGroupProps {
  children: ReactNode;
  className?: string;
}

export function SelectGroup({ children, className = '' }: SelectGroupProps) {
  return <div className={className}>{children}</div>;
}

export interface SelectLabelProps {
  children: ReactNode;
  className?: string;
}

export function SelectLabel({ children, className = '' }: SelectLabelProps) {
  return <div className={`px-4 py-2 text-xs font-semibold text-gray-500 uppercase ${className}`}>{children}</div>;
}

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