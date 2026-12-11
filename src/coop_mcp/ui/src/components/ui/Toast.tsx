import { ReactNode, useState, useEffect, useRef } from 'react';

export interface ToastProps {
  id: string;
  message: ReactNode;
  type?: 'success' | 'error' | 'info' | 'warning';
  duration?: number;
  onClose: (id: string) => void;
}

export function Toast({ id, message, type = 'info', duration = 5000, onClose }: ToastProps) {
  const [visible, setVisible] = useState(true);
  const timeoutRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  useEffect(() => {
    timeoutRef.current = setTimeout(() => {
      setVisible(false);
      setTimeout(() => onClose(id), 300);
    }, duration);

    return () => clearTimeout(timeoutRef.current);
  }, [id, duration, onClose]);

  if (!visible) return null;

  const typeClasses = {
    success: 'bg-[var(--cds-semantic-color-interactive-primary-background)] text-white',
    error: 'bg-[var(--color-danger)] text-white',
    info: 'bg-[var(--color-text-secondary)] text-white',
    warning: 'bg-[var(--color-warning)] text-white',
  };

  return (
    <div className={`flex items-center p-4 rounded-[var(--cds-border-radius-md)] border border-[var(--color-border-light)] ${typeClasses[type]} animate-slide-in`} role="alert">
      <span className="flex-1">{message}</span>
      <button
        onClick={() => onClose(id)}
        className="ml-4 text-white hover:opacity-80"
        aria-label="Close"
      >
        ×
      </button>
    </div>
  );
}

export interface ToastProviderProps {
  children: ReactNode;
}

export function ToastProvider({ children }: ToastProviderProps) {
  const [toasts, setToasts] = useState<Array<{ id: string; message: ReactNode; type?: ToastProps['type']; duration?: number }>>([]);

  const addToast = (message: ReactNode, type: ToastProps['type'] = 'info', duration = 5000) => {
    const id = Math.random().toString(36).substr(2, 9);
    setToasts(prev => [...prev, { id, message, type, duration }]);
    return id;
  };

  const removeToast = (id: string) => {
    setToasts(prev => prev.filter(t => t.id !== id));
  };

  // Allow external components to add toasts via context
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  const _value = { addToast };
  void _value;

  return (
    <>
      {children}
      <div className="fixed bottom-4 right-4 z-50 flex flex-col gap-2 pointer-events-none">
        {toasts.map(toast => (
          <Toast key={toast.id} {...toast} onClose={removeToast} />
        ))}
      </div>
    </>
  );
}

export interface ToasterProps {
  children: ReactNode;
}

export function Toaster({ children }: ToasterProps) {
  return <ToastProvider>{children}</ToastProvider>;
}