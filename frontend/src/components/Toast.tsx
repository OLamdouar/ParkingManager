import { X } from 'lucide-react'
import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from 'react'

export interface ToastContent {
  title: string
  /** Pourquoi, et que faire. */
  text?: string
  kind?: 'info' | 'error'
  /** Affiche un bouton « Réessayer ». */
  retry?: () => void
}
type Toast = ToastContent & { id: number }

const MAX_TOASTS = 4
const ToastContext = createContext<(toast: ToastContent) => void>(() => {})
export const useToast = () => useContext(ToastContext)

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const nextId = useRef(0)

  const close = useCallback((id: number) => setToasts((all) => all.filter((t) => t.id !== id)), [])
  const show = useCallback(
    (toast: ToastContent) => {
      const id = ++nextId.current
      // Le même message répété remplace le précédent, les autres s'empilent
      setToasts((all) =>
        [...all.filter((t) => t.title !== toast.title || t.text !== toast.text), { ...toast, id }].slice(
          -MAX_TOASTS,
        ),
      )
      setTimeout(() => close(id), toast.kind === 'error' ? 10_000 : 4_000)
    },
    [close],
  )

  return (
    <ToastContext value={show}>
      {children}
      <div className="toast-region" role="status" aria-live="polite" aria-relevant="additions">
        {toasts.map((t) => (
          <div key={t.id} className={`toast toast-${t.kind ?? 'info'}`}>
            <div className="toast-body">
              <strong>{t.title}</strong>
              {t.text && <p>{t.text}</p>}
              {t.retry && (
                <button
                  type="button"
                  className="toast-action"
                  onClick={() => {
                    close(t.id)
                    t.retry!()
                  }}
                >
                  Réessayer
                </button>
              )}
            </div>
            <button type="button" className="toast-close" aria-label="Fermer" onClick={() => close(t.id)}>
              <X size={18} aria-hidden="true" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext>
  )
}
