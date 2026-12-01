import React, { createContext, useContext, useState, useCallback } from 'react';
import { CheckCircle2, AlertCircle, AlertTriangle, Info, X } from 'lucide-react';
import clsx from 'clsx';

export type ToastType = 'success' | 'error' | 'warning' | 'info';

export interface Toast {
  id: string;
  type: ToastType;
  title?: string;
  message: string;
}

interface ToastContextType {
  toast: (message: string, type?: ToastType, title?: string) => void;
  success: (message: string, title?: string) => void;
  error: (message: string, title?: string) => void;
  warning: (message: string, title?: string) => void;
  info: (message: string, title?: string) => void;
  dismiss: (id: string) => void;
}

const ToastContext = createContext<ToastContextType | undefined>(undefined);

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);

  const dismiss = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const addToast = useCallback((message: string, type: ToastType = 'info', title?: string) => {
    const id = Math.random().toString(36).substring(2, 9);
    const newToast: Toast = { id, message, type, title };
    setToasts((prev) => [...prev.slice(-2), newToast]); // Keep max 3 toasts

    setTimeout(() => {
      dismiss(id);
    }, 4000);
  }, [dismiss]);

  const success = useCallback((message: string, title?: string) => addToast(message, 'success', title), [addToast]);
  const error = useCallback((message: string, title?: string) => addToast(message, 'error', title), [addToast]);
  const warning = useCallback((message: string, title?: string) => addToast(message, 'warning', title), [addToast]);
  const info = useCallback((message: string, title?: string) => addToast(message, 'info', title), [addToast]);

  return (
    <ToastContext.Provider value={{ toast: addToast, success, error, warning, info, dismiss }}>
      {children}
      <div className="fixed bottom-5 right-5 z-50 flex flex-col space-y-2 pointer-events-none max-w-sm w-full">
        {toasts.map((t) => {
          const typeConfig = {
            success: {
              icon: <CheckCircle2 className="w-5 h-5 text-green-500 shrink-0" />,
              border: 'border-green-200',
              bg: 'bg-white',
              titleColor: 'text-green-900',
            },
            error: {
              icon: <AlertCircle className="w-5 h-5 text-red-500 shrink-0" />,
              border: 'border-red-200',
              bg: 'bg-white',
              titleColor: 'text-red-900',
            },
            warning: {
              icon: <AlertTriangle className="w-5 h-5 text-amber-500 shrink-0" />,
              border: 'border-amber-200',
              bg: 'bg-white',
              titleColor: 'text-amber-900',
            },
            info: {
              icon: <Info className="w-5 h-5 text-blue-500 shrink-0" />,
              border: 'border-blue-200',
              bg: 'bg-white',
              titleColor: 'text-blue-900',
            },
          }[t.type];

          return (
            <div
              key={t.id}
              className={clsx(
                'pointer-events-auto flex items-start gap-3 p-4 rounded-lg shadow-lg border transition-all transform ease-out duration-200',
                typeConfig.bg,
                typeConfig.border
              )}
            >
              {typeConfig.icon}
              <div className="flex-1 min-w-0">
                {t.title && (
                  <h4 className={clsx('text-xs font-semibold uppercase tracking-wider', typeConfig.titleColor)}>
                    {t.title}
                  </h4>
                )}
                <p className="text-sm text-gray-700 leading-snug break-words">{t.message}</p>
              </div>
              <button
                type="button"
                onClick={() => dismiss(t.id)}
                className="text-gray-400 hover:text-gray-600 focus:outline-none p-1 rounded"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const context = useContext(ToastContext);
  if (!context) {
    throw new Error('useToast must be used within a ToastProvider');
  }
  return context;
}
