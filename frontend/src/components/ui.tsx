import { useEffect, useRef, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, type VehicleType } from '../api'

export const VEHICLE_LABEL: Record<VehicleType, string> = { car: 'Voiture', motorcycle: 'Moto' }

/** Plaque d'immatriculation. */
export const Plate = ({ children }: { children: string }) => (
  <span className="plate">
    <span className="plate-text">{children}</span>
  </span>
)

/** Ce qui s'est passé, et que faire. */
export const errorText = (error: Error) =>
  error instanceof ApiError ? `${error.message} ${error.advice}` : error.message

export function ErrorNotice({ error, retry }: { error: Error; retry?: () => void }) {
  return (
    <div className="notice notice-error" role="alert">
      <p>{errorText(error)}</p>
      {retry && (
        <button type="button" className="button button-quiet" onClick={retry}>
          Réessayer
        </button>
      )}
    </div>
  )
}

export const Loading = () => (
  <p className="loading" role="status">
    Chargement…
  </p>
)

export const Empty = ({ title, children }: { title: string; children?: ReactNode }) => (
  <div className="empty">
    <h2>{title}</h2>
    {children}
  </div>
)

export const NeedProfile = ({ reason }: { reason: string }) => (
  <Empty title="Choisissez d'abord un profil">
    <p>{reason}</p>
    <Link className="button" to="/profil">
      Choisir un profil
    </Link>
  </Empty>
)

/** Fenêtre modale native : focus piégé et touche Échap gérés par le navigateur. */
export function Dialog({
  title,
  onClose,
  children,
}: {
  title: string
  onClose: () => void
  children: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault()
        onClose()
      }}
      onClick={(e) => e.target === ref.current && onClose()}
    >
      <div className="dialog-body">
        <h2>{title}</h2>
        {children}
      </div>
    </dialog>
  )
}

export function Confirm({
  title,
  children,
  action,
  pending,
  error,
  onConfirm,
  onClose,
}: {
  title: string
  children: ReactNode
  action: string
  pending: boolean
  error: Error | null
  onConfirm: () => void
  onClose: () => void
}) {
  return (
    <Dialog title={title} onClose={onClose}>
      <p>{children}</p>
      {error && <ErrorNotice error={error} />}
      <div className="actions">
        <button type="button" className="button button-danger" disabled={pending} onClick={onConfirm}>
          {action}
        </button>
        <button type="button" className="button button-quiet" onClick={onClose}>
          Retour
        </button>
      </div>
    </Dialog>
  )
}
