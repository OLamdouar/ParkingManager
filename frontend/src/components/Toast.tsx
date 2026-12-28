import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from 'react'

type Kind = 'info' | 'error'
const ToastContext = createContext<(message: string, kind?: Kind) => void>(() => {})
export const useToast = () => useContext(ToastContext)

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<{ message: string; kind: Kind } | null>(null)
  const timer = useRef(0)

  const show = useCallback((message: string, kind: Kind = 'info') => {
    clearTimeout(timer.current)
    setToast({ message, kind })
    timer.current = window.setTimeout(() => setToast(null), kind === 'error' ? 7000 : 4000)
  }, [])

  return (
    <ToastContext value={show}>
      {children}
      <div className="toast-region" role="status" aria-live="polite">
        {toast && <p className={`toast toast-${toast.kind}`}>{toast.message}</p>}
      </div>
    </ToastContext>
  )
}
